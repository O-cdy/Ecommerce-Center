from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from analytics.cache import cache_get, cache_set
from analytics.cross_site import find_cross_site
from analytics.event_types import BASELINE_EVENT_RAW, event_code
from analytics.filters import (
    QueryFilter,
    known_region_codes,
    region_cn_label,
    region_group_label,
)
from analytics.policy import PricingPolicy
from analytics.variant_label import build_variant_label
from fx.convert import rate_to_base
from fx.service import FxService
from fx.types import FxSnapshot
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")


def captured_is_stale(captured_at: str | None, *, today: str | None = None) -> bool:
    if not captured_at:
        return False
    raw = str(captured_at).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    day = dt.astimezone(SHANGHAI).date().isoformat()
    current = today or datetime.now(SHANGHAI).date().isoformat()
    return day < current


class BoardQueryService:
    def __init__(self, repo: Repository, *, policy: PricingPolicy | None = None):
        self.repo = repo
        self.policy = policy or PricingPolicy()
        self.fx = FxService(repo)

    def overview(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        f = flt.normalized()
        # Disjunctive: overview ignores kpi
        f.kpi = None
        cache_key = (
            f"{project_id}|ov|{f.days}|{','.join(f.brands or [])}|{','.join(f.site_ids or [])}|"
            f"{f.market or ''}|{int(bool(f.market_other))}|"
            f"{','.join(f.regions or [])}|{f.q}|{f.promo}|{f.available}|{f.ever_available}|"
            f"{f.price_min_base}|{f.price_max_base}"
        )
        hit = cache_get(cache_key)
        if hit is not None:
            cached = dict(hit)
            cached["updated_at"] = self._project_updated_at(project_id)
            return cached
        snap = self.fx.resolve_for_project(project_id)
        # Narrow numeric CTE (no title/image blobs) — same filter math as /skus.
        cte_sql, cte_args, where_sql, where_args = self._narrow_sku_cte(
            project_id, f, snap, apply_kpi=False
        )
        self.repo.conn.execute("DROP TABLE IF EXISTS _ov_enriched")
        cte_body = cte_sql.strip()
        if cte_body.upper().startswith("WITH"):
            create_sql = (
                f"CREATE TEMP TABLE _ov_enriched AS {cte_body} "
                f"SELECT variant_id, is_anomaly, is_valid_promo, kpi_down, kpi_up, kpi_oos, kpi_new, price_base, "
                f"brand, site_id, region, base_url "
                f"FROM narrow WHERE 1=1 {where_sql}"
            )
        else:
            create_sql = f"CREATE TEMP TABLE _ov_enriched AS SELECT 1 WHERE 0"
        self.repo.conn.execute(create_sql, [*cte_args, *where_args])
        agg = dict(
            self.repo.conn.execute(
                """
                SELECT
                  SUM(CASE WHEN is_anomaly=1 THEN 1 ELSE 0 END) AS excluded,
                  SUM(CASE WHEN is_valid_promo=1 THEN 1 ELSE 0 END) AS promo,
                  SUM(CASE WHEN kpi_down=1 THEN 1 ELSE 0 END) AS down,
                  SUM(CASE WHEN kpi_up=1 THEN 1 ELSE 0 END) AS up,
                  SUM(CASE WHEN kpi_oos=1 THEN 1 ELSE 0 END) AS oos,
                  SUM(CASE WHEN kpi_new=1 THEN 1 ELSE 0 END) AS new,
                  AVG(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS avg_price_base,
                  MIN(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS min_price_base,
                  MAX(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS max_price_base
                FROM _ov_enriched
                """
            ).fetchone()
        )
        brand_counts = [
            {"value": r["brand"], "count": r["cnt"]}
            for r in self.repo.conn.execute(
                "SELECT brand, COUNT(*) AS cnt FROM _ov_enriched GROUP BY brand ORDER BY brand"
            ).fetchall()
        ]
        sites_facet = []
        for r in self.repo.conn.execute(
            "SELECT site_id, brand, region, base_url, COUNT(*) AS cnt FROM _ov_enriched GROUP BY site_id, brand, region, base_url"
        ).fetchall():
            domain = self._site_domain(r["base_url"] or "")
            sites_facet.append(
                {
                    "value": r["site_id"],
                    "count": r["cnt"],
                    "brand": r["brand"] or "",
                    "region": r["region"] or "",
                    "domain": domain,
                    "label": self._site_label(r["brand"] or "", r["region"] or "", domain),
                }
            )
        sites_facet.sort(key=lambda s: s["label"] or s["value"])
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        kpi = {
            "down": int(agg["down"] or 0),
            "up": int(agg["up"] or 0),
            "promo": int(agg["promo"] or 0),
            "oos": int(agg["oos"] or 0),
            "new": self._count_kpi_new(project_id, cutoff),
            "avg_price_base": round(float(agg["avg_price_base"] or 0), 2),
            "min_price_base": round(float(agg["min_price_base"] or 0), 2),
            "max_price_base": round(float(agg["max_price_base"] or 0), 2),
        }
        insight = self._insight(project_id, f, snap)
        regions_facet = self._region_facets(project_id, f, snap)
        markets_facet = self._market_facets(regions_facet)
        out = {
            "kpi": kpi,
            "insight": insight,
            "facets": {
                "brands": brand_counts,
                "sites": sites_facet,
                "regions": regions_facet,
                "markets": markets_facet,
            },
            "fx_meta": self._fx_meta(snap),
            "updated_at": self._project_updated_at(project_id),
            "excluded_anomaly_count": int(agg["excluded"] or 0),
        }
        cache_set(cache_key, out)
        return out

    def skus(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        """Late materialization: narrow filter/sort/page, then hydrate page text fields."""
        f = flt.normalized()
        if f.group_by == "product":
            return self.products_grouped(project_id, f)
        snap = self.fx.resolve_for_project(project_id)
        conn = self.repo.conn
        narrow_sql, narrow_args, where_sql, where_args = self._narrow_sku_cte(
            project_id, f, snap, apply_kpi=True
        )
        conn.execute("DROP TABLE IF EXISTS _sku_narrow")
        conn.execute(
            f"CREATE TEMP TABLE _sku_narrow AS {narrow_sql.strip()} "
            f"SELECT * FROM narrow WHERE 1=1 {where_sql}",
            [*narrow_args, *where_args],
        )
        count_row = dict(
            conn.execute(
                "SELECT COUNT(*) AS n, SUM(is_anomaly) AS excluded FROM _sku_narrow"
            ).fetchone()
        )
        total = int(count_row["n"] or 0)
        excluded = int(count_row["excluded"] or 0)
        order_sql = self._order_sql(f)
        page_narrow = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM _sku_narrow {order_sql} LIMIT ? OFFSET ?",
                (f.limit, f.offset),
            ).fetchall()
        ]
        page_rows = self._hydrate_sku_page(page_narrow)
        skus = [self._sku_payload(self._row_from_sql(r)) for r in page_rows]
        return {
            "skus": skus,
            "total": total,
            "limit": f.limit,
            "offset": f.offset,
            "group_by": "none",
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": excluded,
        }

    def products_grouped(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        """SQL GROUP BY product_id over the same narrow filter set as /skus."""
        f = flt.normalized()
        f.group_by = "product"
        snap = self.fx.resolve_for_project(project_id)
        conn = self.repo.conn
        narrow_sql, narrow_args, where_sql, where_args = self._narrow_sku_cte(
            project_id, f, snap, apply_kpi=True
        )
        conn.execute("DROP TABLE IF EXISTS _sku_narrow")
        conn.execute(
            f"CREATE TEMP TABLE _sku_narrow AS {narrow_sql.strip()} "
            f"SELECT * FROM narrow WHERE 1=1 {where_sql}",
            [*narrow_args, *where_args],
        )
        excluded_row = dict(
            conn.execute("SELECT SUM(is_anomaly) AS excluded FROM _sku_narrow").fetchone()
        )
        excluded = int(excluded_row["excluded"] or 0)
        conn.execute("DROP TABLE IF EXISTS _sku_products")
        conn.execute(
            """
            CREATE TEMP TABLE _sku_products AS
            SELECT
              product_id,
              COUNT(*) AS variant_count,
              SUM(CASE WHEN IFNULL(available,0)=1 THEN 1 ELSE 0 END) AS available_count,
              SUM(CASE WHEN IFNULL(available,0)=0 THEN 1 ELSE 0 END) AS oos_count,
              SUM(CASE WHEN IFNULL(is_valid_promo,0)=1 THEN 1 ELSE 0 END) AS promo_count,
              MIN(CASE WHEN price IS NOT NULL AND price > 0 THEN price END) AS price_min,
              MAX(CASE WHEN price IS NOT NULL AND price > 0 THEN price END) AS price_max,
              MIN(CASE WHEN price_base IS NOT NULL THEN price_base END) AS price_min_base,
              MAX(CASE WHEN price_base IS NOT NULL THEN price_base END) AS price_max_base,
              MIN(CASE WHEN discount_rate IS NOT NULL THEN discount_rate END) AS discount_min,
              MAX(CASE WHEN discount_rate IS NOT NULL THEN discount_rate END) AS discount_max,
              MAX(captured_at) AS captured_at,
              MAX(brand) AS brand,
              MAX(site_id) AS site_id,
              MAX(region) AS region,
              MAX(currency) AS currency
            FROM _sku_narrow
            WHERE product_id IS NOT NULL AND product_id != ''
            GROUP BY product_id
            """
        )
        total = int(conn.execute("SELECT COUNT(*) AS n FROM _sku_products").fetchone()["n"] or 0)
        order_sql = self._product_order_sql(f)
        page = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM _sku_products {order_sql} LIMIT ? OFFSET ?",
                (f.limit, f.offset),
            ).fetchall()
        ]
        products = [self._hydrate_product_row(r) for r in page]
        return {
            "products": products,
            "skus": [],
            "total": total,
            "limit": f.limit,
            "offset": f.offset,
            "group_by": "product",
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": excluded,
        }

    def product_variants(self, project_id: str, product_id: str, flt: QueryFilter) -> dict[str, Any]:
        """Paginated variants for one product (expand + drawer ladder)."""
        raw_limit = int(flt.limit or 15)
        f = flt.normalized()
        f.group_by = "none"
        f.product_id = product_id
        f.limit = max(1, min(50, raw_limit))
        snap = self.fx.resolve_for_project(project_id)
        conn = self.repo.conn
        narrow_sql, narrow_args, where_sql, where_args = self._narrow_sku_cte(
            project_id, f, snap, apply_kpi=True
        )
        conn.execute("DROP TABLE IF EXISTS _sku_narrow")
        conn.execute(
            f"CREATE TEMP TABLE _sku_narrow AS {narrow_sql.strip()} "
            f"SELECT * FROM narrow WHERE 1=1 {where_sql}",
            [*narrow_args, *where_args],
        )
        total = int(conn.execute("SELECT COUNT(*) AS n FROM _sku_narrow").fetchone()["n"] or 0)
        title_row = conn.execute(
            "SELECT title FROM products WHERE id=? AND project_id=?",
            (product_id, project_id),
        ).fetchone()
        product_title = (dict(title_row)["title"] if title_row else "") or ""
        order_sql = self._order_sql(f)
        page_narrow = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM _sku_narrow {order_sql} LIMIT ? OFFSET ?",
                (f.limit, f.offset),
            ).fetchall()
        ]
        page_rows = self._hydrate_sku_page(page_narrow)
        variants = [self._sku_payload(self._row_from_sql(r)) for r in page_rows]
        return {
            "product_id": product_id,
            "product_title": product_title,
            "total": total,
            "limit": f.limit,
            "offset": f.offset,
            "variants": variants,
            "fx_meta": self._fx_meta(snap),
        }

    def _product_order_sql(self, f: QueryFilter) -> str:
        direction = "DESC" if f.order == "desc" else "ASC"
        if f.sort == "price_min":
            return f"ORDER BY (price_min_base IS NULL) ASC, price_min_base {direction}, product_id ASC"
        if f.sort == "discount_max":
            return f"ORDER BY (discount_max IS NULL) ASC, discount_max {direction}, product_id ASC"
        if f.sort == "variant_count":
            return f"ORDER BY variant_count {direction}, product_id ASC"
        # Default: prefer products with any in-stock variant, then latest capture
        return (
            f"ORDER BY CASE WHEN available_count > 0 THEN 0 ELSE 1 END, "
            f"(captured_at IS NULL OR captured_at='') ASC, captured_at {direction}, product_id ASC"
        )

    def _hydrate_product_row(self, agg: dict[str, Any]) -> dict[str, Any]:
        pid = agg.get("product_id")
        sample = self.repo.conn.execute(
            """
            SELECT n.variant_id, n.captured_at, v.sku, v.option_values, p.title
            FROM _sku_narrow n
            JOIN variants v ON v.id = n.variant_id
            JOIN products p ON p.id = v.product_id
            WHERE n.product_id=?
            ORDER BY (n.captured_at IS NULL OR n.captured_at='') ASC, n.captured_at DESC, n.variant_id ASC
            LIMIT 1
            """,
            (pid,),
        ).fetchone()
        sample_d = dict(sample) if sample else {}
        title = sample_d.get("title") or ""
        return {
            "product_id": pid,
            "product_title": title,
            "brand": agg.get("brand"),
            "site_id": agg.get("site_id"),
            "region": agg.get("region"),
            "variant_count": int(agg.get("variant_count") or 0),
            "price_min": agg.get("price_min"),
            "price_max": agg.get("price_max"),
            "price_min_base": agg.get("price_min_base"),
            "price_max_base": agg.get("price_max_base"),
            "currency": agg.get("currency"),
            "discount_min": agg.get("discount_min"),
            "discount_max": agg.get("discount_max"),
            "available_count": int(agg.get("available_count") or 0),
            "oos_count": int(agg.get("oos_count") or 0),
            "promo_count": int(agg.get("promo_count") or 0),
            "captured_at": agg.get("captured_at"),
            "stale": captured_is_stale(agg.get("captured_at")),
            "sample_variant_id": sample_d.get("variant_id"),
            "sample_sku": sample_d.get("sku"),
            "sample_variant_label": build_variant_label(sample_d.get("option_values"), title),
        }

    def _hydrate_sku_page(self, page_narrow: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not page_narrow:
            return []
        ids = [r["variant_id"] for r in page_narrow]
        ph = ",".join("?" * len(ids))
        text_rows = {
            r["variant_id"]: dict(r)
            for r in self.repo.conn.execute(
                f"""
                SELECT v.id AS variant_id, v.product_id AS product_id, v.sku, v.option_values, v.ever_available,
                       p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                       s.region, s.base_url, l.raw_payload_path
                FROM variants v
                JOIN products p ON p.id = v.product_id
                JOIN sites s ON s.id = v.site_id
                LEFT JOIN variant_latest l ON l.variant_id = v.id
                WHERE v.id IN ({ph})
                """,
                ids,
            ).fetchall()
        }
        out: list[dict[str, Any]] = []
        for n in page_narrow:
            merged = dict(n)
            merged.update(text_rows.get(n["variant_id"]) or {})
            out.append(merged)
        return out

    def _narrow_sku_cte(
        self,
        project_id: str,
        f: QueryFilter,
        snap: FxSnapshot,
        *,
        apply_kpi: bool,
    ) -> tuple[str, list[Any], str, list[Any]]:
        """Numeric/ID-only CTE for filter/sort — no title/image blobs in TEMP."""
        values_sql, fx_args = self._fx_values_sql(snap)
        thr = int(self.policy.placeholder_usd_threshold)
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        base_where = " WHERE l.project_id=? "
        base_args: list[Any] = [project_id]
        if f.site_ids:
            ph = ",".join("?" * len(f.site_ids))
            base_where += f" AND s.id IN ({ph})"
            base_args.extend(f.site_ids)
        if f.brands:
            ph = ",".join("?" * len(f.brands))
            base_where += f" AND s.brand IN ({ph})"
            base_args.extend(f.brands)
        if f.regions:
            ph = ",".join("?" * len(f.regions))
            base_where += f" AND UPPER(IFNULL(s.region,'')) IN ({ph})"
            base_args.extend([r.upper() for r in f.regions])
        elif f.market_other:
            known = sorted(known_region_codes())
            if known:
                ph = ",".join("?" * len(known))
                base_where += f" AND UPPER(IFNULL(s.region,'')) NOT IN ({ph})"
                base_args.extend(known)
        elif f.market:
            # market set but intersection emptied → match nothing
            base_where += " AND 1=0"
        join_products = ""
        if f.q:
            join_products = "JOIN products p ON p.id = v.product_id"
            base_where += (
                " AND (p.title LIKE ? OR p.handle LIKE ? OR IFNULL(v.sku,'') LIKE ?"
                " OR IFNULL(v.option_values,'') LIKE ?)"
            )
            qlike = f"%{f.q}%"
            base_args.extend([qlike, qlike, qlike, qlike])
        if f.product_id:
            base_where += " AND v.product_id=?"
            base_args.append(f.product_id)
        if f.available is True:
            base_where += " AND l.available=1"
        elif f.available is False:
            base_where += " AND l.available=0"
        if f.ever_available is True:
            base_where += " AND v.ever_available=1"

        # Scheme C baseline only when filtering kpi=new (overview counts via _count_kpi_new).
        need_baseline = bool(apply_kpi and f.kpi == "new")
        if need_baseline:
            baseline_cte = f"""
            , site_baseline AS (
              SELECT site_id, MIN(date(first_seen_at, '+8 hours')) AS baseline_date
              FROM variants
              WHERE project_id=? AND first_seen_at IS NOT NULL AND first_seen_at != ''
              GROUP BY site_id
            )"""
            kpi_new_expr = """
                     CASE
                       WHEN v.first_seen_at IS NOT NULL AND v.first_seen_at >= ?
                            AND sb.baseline_date IS NOT NULL
                            AND date(v.first_seen_at, '+8 hours') > sb.baseline_date
                       THEN 1 ELSE 0
                     END AS kpi_new"""
            baseline_join = "LEFT JOIN site_baseline sb ON sb.site_id = v.site_id"
            baseline_args: list[Any] = [project_id, cutoff]
        else:
            baseline_cte = ""
            kpi_new_expr = "0 AS kpi_new"
            baseline_join = ""
            baseline_args = []

        cte_sql = f"""
            WITH fx(currency, rate_to_base, rate_to_usd) AS (VALUES {values_sql})
            {baseline_cte}
            , narrow AS (
              SELECT v.id AS variant_id, v.product_id AS product_id, v.first_seen_at, v.ever_available,
                     s.id AS site_id, s.brand, s.region, s.base_url,
                     l.price, l.compare_at_price, l.available, l.currency, l.captured_at,
                     l.delta_native AS delta_native,
                     l.prev_price AS prev_price,
                     fx.rate_to_base AS rate_to_base,
                     fx.rate_to_usd AS rate_to_usd,
                     CASE
                       WHEN l.price IS NULL OR l.price <= 0 THEN 1
                       WHEN fx.rate_to_usd IS NOT NULL
                            AND (l.price * fx.rate_to_usd / 100.0) >= {thr} THEN 1
                       ELSE 0
                     END AS is_anomaly,
                     CASE
                       WHEN l.price IS NULL OR l.price <= 0 THEN 'zero_or_negative'
                       WHEN fx.rate_to_usd IS NOT NULL
                            AND (l.price * fx.rate_to_usd / 100.0) >= {thr} THEN 'placeholder_price'
                       ELSE ''
                     END AS anomaly_flag,
                     CASE
                       WHEN l.price IS NOT NULL AND fx.rate_to_base IS NOT NULL
                            AND NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                       THEN l.price * fx.rate_to_base
                       ELSE NULL
                     END AS price_base,
                     CASE
                       WHEN NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                            AND l.compare_at_price IS NOT NULL AND l.compare_at_price > l.price
                       THEN 1 ELSE 0
                     END AS is_valid_promo,
                     CASE
                       WHEN NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                            AND l.compare_at_price IS NOT NULL AND l.compare_at_price > l.price AND l.compare_at_price > 0
                       THEN ROUND((l.compare_at_price - l.price) * 1.0 / l.compare_at_price, 4)
                       ELSE NULL
                     END AS discount_rate,
                     CASE WHEN l.delta_native IS NOT NULL AND l.delta_native < 0 THEN 1 ELSE 0 END AS kpi_down,
                     CASE WHEN l.delta_native IS NOT NULL AND l.delta_native > 0 THEN 1 ELSE 0 END AS kpi_up,
                     CASE WHEN IFNULL(l.available, 0) = 0 THEN 1 ELSE 0 END AS kpi_oos,
                     {kpi_new_expr},
                     CASE WHEN fx.rate_to_base IS NULL THEN 1 ELSE 0 END AS fx_missing
              FROM variant_latest l
              JOIN variants v ON v.id = l.variant_id
              {join_products}
              JOIN sites s ON s.id = v.site_id
              {baseline_join}
              LEFT JOIN fx ON fx.currency = UPPER(COALESCE(l.currency, 'USD'))
              {base_where}
            )
        """
        cte_args: list[Any] = [*fx_args, *baseline_args, *base_args]
        where_sql = ""
        where_args: list[Any] = []
        if f.promo is True:
            where_sql += " AND is_valid_promo=1"
        elif f.promo is False:
            where_sql += " AND is_valid_promo=0"
        if f.price_min_base is not None:
            where_sql += " AND price_base IS NOT NULL AND price_base >= ?"
            where_args.append(f.price_min_base)
        if f.price_max_base is not None:
            where_sql += " AND price_base IS NOT NULL AND price_base <= ?"
            where_args.append(f.price_max_base)
        if apply_kpi and f.kpi:
            if f.kpi == "down":
                where_sql += " AND kpi_down=1"
            elif f.kpi == "up":
                where_sql += " AND kpi_up=1"
            elif f.kpi == "promo":
                where_sql += " AND is_valid_promo=1"
            elif f.kpi == "oos":
                where_sql += " AND kpi_oos=1"
            elif f.kpi == "new":
                where_sql += " AND kpi_new=1"
        return cte_sql, cte_args, where_sql, where_args

    def sku_detail(self, project_id: str, variant_id: str, flt: QueryFilter) -> dict[str, Any] | None:
        f = flt.normalized()
        snap = self.fx.resolve_for_project(project_id)
        base_row = self.repo.conn.execute(
            """
            SELECT v.id AS variant_id, v.product_id AS product_id, v.sku, v.first_seen_at, v.ever_available, v.option_values,
                   p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                   s.id AS site_id, s.brand, s.region, s.base_url, s.currency AS site_currency,
                   l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.raw_payload_path,
                   l.prev_price, l.delta_native
            FROM variants v
            JOIN products p ON p.id = v.product_id
            JOIN sites s ON s.id = v.site_id
            LEFT JOIN variant_latest l ON l.variant_id = v.id
            WHERE v.project_id=? AND v.id=?
            """,
            (project_id, variant_id),
        ).fetchone()
        if not base_row:
            return None
        enriched = self._enrich_row(dict(base_row), snap, days=f.days)
        # Prefer write-time prev_price on latest; keep enrich delta if missing.
        if base_row["prev_price"] is not None:
            enriched["prev_price"] = base_row["prev_price"]
        if base_row["delta_native"] is not None and enriched.get("delta_native") is None:
            enriched["delta_native"] = base_row["delta_native"]
        window = f.window
        daily_sql = """
            SELECT business_date, min_effective_price, compare_at_price, currency, available_any
            FROM variant_daily WHERE variant_id=? ORDER BY business_date ASC
        """
        daily_rows = [dict(d) for d in self.repo.conn.execute(daily_sql, (variant_id,)).fetchall()]
        if window != "all":
            n = int(window)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=n)).date().isoformat()
            daily_rows = [d for d in daily_rows if d["business_date"] >= cutoff]
        daily = []
        for d in daily_rows:
            cur = d.get("currency") or enriched.get("currency") or "USD"
            mult = rate_to_base(cur, snap)
            price = d.get("min_effective_price")
            price_base = None if price is None or mult is None else float(Decimal(price) * mult)
            compare = d.get("compare_at_price")
            compare_base = None if compare is None or mult is None else float(Decimal(compare) * mult)
            daily.append(
                {
                    **d,
                    "price_native": price,
                    "price_base": price_base,
                    "compare_at_native": compare,
                    "compare_at_base": compare_base,
                }
            )
        events = [
            {**dict(e), "event_type": event_code(e["event_type"])}
            for e in self.repo.conn.execute(
                """
                SELECT event_type, price, prev_price, compare_at_price, available, currency, captured_at, detail
                FROM variant_events WHERE variant_id=? ORDER BY captured_at DESC LIMIT 100
                """,
                (variant_id,),
            ).fetchall()
        ]
        cross = find_cross_site(self.repo, project_id=project_id, variant_id=variant_id)
        self_base = enriched.get("price_base")
        for c in cross:
            mult = rate_to_base(c.get("currency") or "USD", snap)
            price = c.get("price")
            c["price_base"] = None if price is None or mult is None else float(Decimal(price) * mult)
            cur_c = c.get("currency") or "USD"
            usd_mult = self._rate_to_usd(cur_c, snap)
            flags = self.policy.anomaly_flags(
                price=c.get("price"),
                currency=cur_c,
                rate_to_usd=usd_mult,
            )
            c["anomaly_flags"] = flags
            # Relative delta only for clean L1 rows
            if (
                c.get("match_tier") == "l1"
                and self_base
                and c.get("price_base")
                and not flags
                and not enriched.get("anomaly_flags")
            ):
                try:
                    c["delta_pct_vs_self"] = round(
                        (float(c["price_base"]) - float(self_base)) / abs(float(self_base)) * 100,
                        1,
                    )
                except Exception:
                    c["delta_pct_vs_self"] = None
            else:
                c["delta_pct_vs_self"] = None
        cross.sort(
            key=lambda m: (
                0 if m.get("match_tier") == "l1" else 1,
                1 if m.get("price_base") is None or m.get("anomaly_flags") else 0,
                m.get("price_base") if m.get("price_base") is not None else 1e30,
            )
        )
        return {
            "latest": self._sku_payload(enriched),
            "daily": daily,
            "events": events,
            "cross_site": cross,
            "anomaly": {"flags": enriched["anomaly_flags"]},
            "raw_trace": {
                "price": enriched.get("price"),
                "compare_at_price": enriched.get("compare_at_price"),
                "currency": enriched.get("currency"),
                "raw_payload_path": enriched.get("raw_payload_path"),
            },
            "fx_meta": self._fx_meta(snap),
            "window": window,
        }

    def _fx_values_sql(self, snap: FxSnapshot) -> tuple[str, list[Any]]:
        triples = self.fx.cte_triples(snap)
        if not triples:
            triples = [(snap.base or "USD", 1.0, 1.0 if (snap.base or "USD") == "USD" else None)]
        values_sql = ",".join(["(?,?,?)"] * len(triples))
        args: list[Any] = []
        for cur, rb, ru in triples:
            args.extend([cur, rb, ru])
        return values_sql, args

    def _enriched_cte(
        self,
        project_id: str,
        f: QueryFilter,
        snap: FxSnapshot,
        *,
        need_delta: bool,
        apply_kpi: bool = False,
    ) -> tuple[str, list[Any], str, list[Any], str]:
        """Build WITH fx(..., rate_to_usd) + enriched CTE. Filters return as where_sql."""
        values_sql, fx_args = self._fx_values_sql(snap)
        thr = int(self.policy.placeholder_usd_threshold)
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Write-time delta on variant_latest — no read-time variant_daily window.
        prev_cte = ""
        prev_join = ""
        prev_args: list[Any] = []
        delta_expr = "l.delta_native"
        kpi_down_expr = (
            "CASE WHEN l.delta_native IS NOT NULL AND l.delta_native < 0 THEN 1 ELSE 0 END"
        )
        kpi_up_expr = (
            "CASE WHEN l.delta_native IS NOT NULL AND l.delta_native > 0 THEN 1 ELSE 0 END"
        )

        # Drive from variant_latest so project/captured_at indexes apply.
        base_where = " WHERE l.project_id=? "
        base_args: list[Any] = [project_id]
        if f.site_ids:
            ph = ",".join("?" * len(f.site_ids))
            base_where += f" AND s.id IN ({ph})"
            base_args.extend(f.site_ids)
        if f.brands:
            ph = ",".join("?" * len(f.brands))
            base_where += f" AND s.brand IN ({ph})"
            base_args.extend(f.brands)
        if f.regions:
            ph = ",".join("?" * len(f.regions))
            base_where += f" AND UPPER(IFNULL(s.region,'')) IN ({ph})"
            base_args.extend([r.upper() for r in f.regions])
        elif f.market_other:
            known = sorted(known_region_codes())
            if known:
                ph = ",".join("?" * len(known))
                base_where += f" AND UPPER(IFNULL(s.region,'')) NOT IN ({ph})"
                base_args.extend(known)
        elif f.market:
            base_where += " AND 1=0"
        if f.q:
            base_where += (
                " AND (p.title LIKE ? OR p.handle LIKE ? OR IFNULL(v.sku,'') LIKE ?"
                " OR IFNULL(v.option_values,'') LIKE ?)"
            )
            qlike = f"%{f.q}%"
            base_args.extend([qlike, qlike, qlike, qlike])
        if f.available is True:
            base_where += " AND l.available=1"
        elif f.available is False:
            base_where += " AND l.available=0"
        if f.ever_available is True:
            base_where += " AND v.ever_available=1"

        cte_sql = f"""
            WITH fx(currency, rate_to_base, rate_to_usd) AS (VALUES {values_sql})
            {prev_cte}
            , site_baseline AS (
              SELECT site_id, MIN(date(first_seen_at, '+8 hours')) AS baseline_date
              FROM variants
              WHERE project_id=? AND first_seen_at IS NOT NULL AND first_seen_at != ''
              GROUP BY site_id
            )
            , enriched AS (
              SELECT v.id AS variant_id, v.sku, v.first_seen_at, v.ever_available, v.option_values,
                     p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                     s.id AS site_id, s.brand, s.region, s.base_url,
                     l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.raw_payload_path,
                     l.prev_price AS prev_price,
                     fx.rate_to_base AS rate_to_base,
                     fx.rate_to_usd AS rate_to_usd,
                     CASE
                       WHEN l.price IS NULL OR l.price <= 0 THEN 1
                       WHEN fx.rate_to_usd IS NOT NULL
                            AND (l.price * fx.rate_to_usd / 100.0) >= {thr} THEN 1
                       ELSE 0
                     END AS is_anomaly,
                     CASE
                       WHEN l.price IS NULL OR l.price <= 0 THEN 'zero_or_negative'
                       WHEN fx.rate_to_usd IS NOT NULL
                            AND (l.price * fx.rate_to_usd / 100.0) >= {thr} THEN 'placeholder_price'
                       ELSE ''
                     END AS anomaly_flag,
                     CASE
                       WHEN l.price IS NOT NULL AND fx.rate_to_base IS NOT NULL
                            AND NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                       THEN l.price * fx.rate_to_base
                       ELSE NULL
                     END AS price_base,
                     {delta_expr} AS delta_native,
                     CASE
                       WHEN NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                            AND l.compare_at_price IS NOT NULL AND l.compare_at_price > l.price
                       THEN 1 ELSE 0
                     END AS is_valid_promo,
                     CASE
                       WHEN NOT (l.price IS NULL OR l.price <= 0)
                            AND NOT (fx.rate_to_usd IS NOT NULL AND (l.price * fx.rate_to_usd / 100.0) >= {thr})
                            AND l.compare_at_price IS NOT NULL AND l.compare_at_price > l.price AND l.compare_at_price > 0
                       THEN ROUND((l.compare_at_price - l.price) * 1.0 / l.compare_at_price, 4)
                       ELSE NULL
                     END AS discount_rate,
                     {kpi_down_expr} AS kpi_down,
                     {kpi_up_expr} AS kpi_up,
                     CASE WHEN IFNULL(l.available, 0) = 0 THEN 1 ELSE 0 END AS kpi_oos,
                     CASE
                       WHEN v.first_seen_at IS NOT NULL AND v.first_seen_at >= ?
                            AND sb.baseline_date IS NOT NULL
                            AND date(v.first_seen_at, '+8 hours') > sb.baseline_date
                       THEN 1 ELSE 0
                     END AS kpi_new,
                     CASE WHEN fx.rate_to_base IS NULL THEN 1 ELSE 0 END AS fx_missing
              FROM variant_latest l
              JOIN variants v ON v.id = l.variant_id
              JOIN products p ON p.id = v.product_id
              JOIN sites s ON s.id = v.site_id
              LEFT JOIN site_baseline sb ON sb.site_id = v.site_id
              LEFT JOIN fx ON fx.currency = UPPER(COALESCE(l.currency, 'USD'))
              {prev_join}
              {base_where}
            )
        """
        cte_args: list[Any] = [*fx_args, *prev_args, project_id, cutoff, *base_args]

        where_sql = ""
        where_args: list[Any] = []
        if f.promo is True:
            where_sql += " AND is_valid_promo=1"
        elif f.promo is False:
            where_sql += " AND is_valid_promo=0"
        if f.price_min_base is not None:
            where_sql += " AND price_base IS NOT NULL AND price_base >= ?"
            where_args.append(f.price_min_base)
        if f.price_max_base is not None:
            where_sql += " AND price_base IS NOT NULL AND price_base <= ?"
            where_args.append(f.price_max_base)
        if apply_kpi and f.kpi:
            if f.kpi == "down":
                where_sql += " AND kpi_down=1"
            elif f.kpi == "up":
                where_sql += " AND kpi_up=1"
            elif f.kpi == "promo":
                where_sql += " AND is_valid_promo=1"
            elif f.kpi == "oos":
                where_sql += " AND kpi_oos=1"
            elif f.kpi == "new":
                where_sql += " AND kpi_new=1"
        return cte_sql, cte_args, where_sql, where_args, cutoff

    @staticmethod
    def _order_sql(f: QueryFilter) -> str:
        reverse = f.order == "desc"
        sort = f.sort
        if sort == "price":
            dir_ = "DESC" if reverse else "ASC"
            return f"ORDER BY CASE WHEN is_anomaly=1 OR price_base IS NULL THEN 1 ELSE 0 END, price_base {dir_}, variant_id ASC"
        if sort == "delta":
            dir_ = "DESC" if reverse else "ASC"
            return f"ORDER BY CASE WHEN is_anomaly=1 OR delta_native IS NULL THEN 1 ELSE 0 END, delta_native {dir_}, variant_id ASC"
        if sort == "discount":
            dir_ = "DESC" if reverse else "ASC"
            return f"ORDER BY CASE WHEN is_anomaly=1 OR discount_rate IS NULL THEN 1 ELSE 0 END, discount_rate {dir_}, variant_id ASC"
        if sort == "first_seen_at":
            dir_ = "DESC" if reverse else "ASC"
            return (
                f"ORDER BY CASE WHEN is_anomaly=1 THEN 1 ELSE 0 END, "
                f"CASE WHEN first_seen_at IS NULL OR first_seen_at='' THEN 1 ELSE 0 END, "
                f"first_seen_at {dir_}, variant_id ASC"
            )
        # Default updated_at: in-stock first → non-anomaly → latest capture
        dir_ = "DESC" if reverse else "ASC"
        return (
            f"ORDER BY CASE WHEN IFNULL(available,0)=1 THEN 0 ELSE 1 END, "
            f"CASE WHEN is_anomaly=1 OR price_base IS NULL THEN 1 ELSE 0 END, "
            f"CASE WHEN captured_at IS NULL OR captured_at='' THEN 1 ELSE 0 END, "
            f"captured_at {dir_}, variant_id ASC"
        )

    @staticmethod
    def _row_from_sql(r: dict[str, Any]) -> dict[str, Any]:
        flag = (r.get("anomaly_flag") or "").strip()
        flags = [flag] if flag else []
        r = dict(r)
        r["anomaly_flags"] = flags
        r["is_valid_promo"] = bool(r.get("is_valid_promo"))
        r["kpi_down"] = bool(r.get("kpi_down"))
        r["kpi_up"] = bool(r.get("kpi_up"))
        r["kpi_oos"] = bool(r.get("kpi_oos"))
        r["kpi_new"] = bool(r.get("kpi_new"))
        r["fx_missing"] = bool(r.get("fx_missing"))
        return r

    def _attach_page_deltas(self, rows: list[dict[str, Any]]) -> None:
        """Batch prior-day delta for a page only (avoids full-project window scan)."""
        if not rows:
            return
        ids = [r["variant_id"] for r in rows]
        ph = ",".join("?" * len(ids))
        sql = f"""
            WITH ranked AS (
              SELECT variant_id, currency, min_effective_price,
                     ROW_NUMBER() OVER (
                       PARTITION BY variant_id, currency ORDER BY business_date DESC
                     ) AS rn
              FROM variant_daily
              WHERE variant_id IN ({ph}) AND min_effective_price IS NOT NULL
            )
            SELECT variant_id, currency, min_effective_price AS prev_price
            FROM ranked WHERE rn = 2
        """
        prev_map: dict[tuple[str, str], int] = {}
        for r in self.repo.conn.execute(sql, ids).fetchall():
            prev_map[(r["variant_id"], r["currency"])] = int(r["prev_price"])
        for r in rows:
            cur = r.get("currency") or "USD"
            prev = prev_map.get((r["variant_id"], cur))
            price = r.get("price")
            if prev is None or price is None:
                r["delta_native"] = None
                r["kpi_down"] = 0
                r["kpi_up"] = 0
            else:
                delta = int(price) - int(prev)
                r["delta_native"] = delta
                r["kpi_down"] = 1 if delta < 0 else 0
                r["kpi_up"] = 1 if delta > 0 else 0

    def _enrich_row(self, row: dict[str, Any], snap: FxSnapshot, *, days: int | None) -> dict[str, Any]:
        """Detail-path enrich (single row); uses rate_to_usd for placeholder."""
        cur = (row.get("currency") or "USD").upper()
        usd_mult = self._rate_to_usd(cur, snap)
        flags = self.policy.anomaly_flags(price=row.get("price"), currency=cur, rate_to_usd=usd_mult)
        mult = rate_to_base(cur, snap)
        price = row.get("price")
        price_base = None
        if price is not None and mult is not None:
            price_base = float(Decimal(price) * mult)
        price_base_for_sort = None if flags else price_base
        compare = row.get("compare_at_price")
        valid_promo = self.policy.is_valid_promo(price=price, compare_at=compare, anomaly_flags=flags)
        # batch-less delta for detail only
        delta = None
        if price is not None:
            drows = self.repo.conn.execute(
                """
                SELECT min_effective_price FROM variant_daily
                WHERE variant_id=? AND currency=? AND min_effective_price IS NOT NULL
                ORDER BY business_date DESC LIMIT 5
                """,
                (row["variant_id"], cur),
            ).fetchall()
            if len(drows) >= 2 and drows[1]["min_effective_price"] is not None:
                delta = int(price) - int(drows[1]["min_effective_price"])
        discount = None
        if valid_promo and compare and price is not None and compare > 0:
            discount = round((compare - price) / compare, 4)
        first_seen = row.get("first_seen_at") or ""
        kpi_new = False
        if days and first_seen:
            try:
                cutoff = datetime.now(timezone.utc) - timedelta(days=days)
                fs = datetime.fromisoformat(first_seen.replace("Z", "+00:00"))
                if fs >= cutoff:
                    site_id = row.get("site_id")
                    baseline = None
                    if site_id:
                        br = self.repo.conn.execute(
                            """
                            SELECT MIN(date(first_seen_at, '+8 hours')) AS baseline_date
                            FROM variants
                            WHERE site_id=? AND first_seen_at IS NOT NULL AND TRIM(first_seen_at) != ''
                            """,
                            (site_id,),
                        ).fetchone()
                        baseline = br["baseline_date"] if br else None
                    fs_date = self.repo.conn.execute(
                        "SELECT date(?, '+8 hours') AS d", (first_seen,)
                    ).fetchone()["d"]
                    kpi_new = baseline is not None and fs_date is not None and fs_date > baseline
            except Exception:
                kpi_new = False
        row.update(
            {
                "anomaly_flags": flags,
                "price_base": price_base_for_sort,
                "price_base_raw": price_base,
                "delta_native": delta,
                "is_valid_promo": valid_promo,
                "discount_rate": discount,
                "kpi_down": delta is not None and delta < 0,
                "kpi_up": delta is not None and delta > 0,
                "kpi_oos": not bool(row.get("available")),
                "kpi_new": kpi_new,
                "fx_missing": mult is None,
            }
        )
        return row

    def _rate_to_usd(self, currency: str, snap: FxSnapshot) -> Decimal | None:
        # Convert via base: native→base→USD requires USD in rates
        to_base = rate_to_base(currency, snap)
        if to_base is None:
            return None
        if snap.base == "USD":
            return to_base
        usd_from_base = snap.rate_to_base("USD")
        if usd_from_base is None or usd_from_base == 0:
            return None
        # amount_usd = amount_base * usd_rate (units USD per 1 base)
        return to_base * usd_from_base

    def _sort_rows(self, rows: list[dict[str, Any]], f: QueryFilter) -> list[dict[str, Any]]:
        """Stable sort: anomalies/NULL always sink; tie-break by variant_id.

        For price/delta/discount use (is_bad, signed_value, variant_id) with
        ascending compound key (signed flipped when order=desc).
        """
        reverse = f.order == "desc"
        sort = f.sort

        if sort in ("price", "delta", "discount"):

            def num_key(r: dict[str, Any]):
                if sort == "price":
                    v = r.get("price_base")
                elif sort == "delta":
                    v = r.get("delta_native")
                else:
                    v = r.get("discount_rate")
                is_bad = 1 if (r.get("anomaly_flags") or v is None) else 0
                signed = 0.0 if v is None else float(v)
                if reverse and v is not None:
                    signed = -signed
                return (is_bad, signed, str(r.get("variant_id") or ""))

            return sorted(rows, key=num_key)

        field = "first_seen_at" if sort == "first_seen_at" else "captured_at"
        present = [r for r in rows if r.get(field)]
        missing = [r for r in rows if not r.get(field)]
        present_sorted = sorted(
            present,
            key=lambda r: (r.get(field) or "", str(r.get("variant_id") or "")),
            reverse=reverse,
        )
        missing_sorted = sorted(missing, key=lambda r: str(r.get("variant_id") or ""))
        return present_sorted + missing_sorted

    def _sku_payload(self, r: dict[str, Any]) -> dict[str, Any]:
        title = r.get("title")
        return {
            "variant_id": r.get("variant_id"),
            "product_id": r.get("product_id"),
            "sku": r.get("sku"),
            "handle": r.get("handle"),
            "title": title,
            "product_title": title,
            "variant_label": build_variant_label(r.get("option_values"), title),
            "brand": r.get("brand"),
            "site_id": r.get("site_id"),
            "region": r.get("region"),
            "base_url": r.get("base_url"),
            "option_values": r.get("option_values"),
            "featured_image": r.get("featured_image"),
            "source_url": r.get("source_url"),
            "price": r.get("price"),
            "prev_price": r.get("prev_price"),
            "compare_at_price": r.get("compare_at_price"),
            "price_base": r.get("price_base"),
            "currency": r.get("currency"),
            "available": bool(r.get("available")),
            "ever_available": bool(r.get("ever_available")),
            "captured_at": r.get("captured_at"),
            "stale": captured_is_stale(r.get("captured_at")),
            "first_seen_at": r.get("first_seen_at"),
            "delta_native": r.get("delta_native"),
            "discount_rate": r.get("discount_rate"),
            "anomaly_flags": r.get("anomaly_flags") or [],
            "is_valid_promo": bool(r.get("is_valid_promo")),
            "fx_missing": bool(r.get("fx_missing")),
        }

    def _region_facets(self, project_id: str, f: QueryFilter, snap: FxSnapshot) -> list[dict[str, Any]]:
        """Region facet counts ignore the selected region/market so users can switch areas."""
        f2 = f.normalized()
        f2.regions = []
        f2.market = None
        f2.market_other = False
        # Ignore selected sites so choosing a site does not lock the market facet.
        f2.site_ids = []
        cte_sql, cte_args, where_sql, where_args = self._narrow_sku_cte(
            project_id, f2, snap, apply_kpi=False
        )
        self.repo.conn.execute("DROP TABLE IF EXISTS _ov_regions")
        cte_body = cte_sql.strip()
        self.repo.conn.execute(
            f"CREATE TEMP TABLE _ov_regions AS {cte_body} "
            f"SELECT region, COUNT(*) AS cnt FROM narrow WHERE 1=1 {where_sql} GROUP BY region",
            [*cte_args, *where_args],
        )
        groups: dict[str, dict[str, Any]] = {}
        for r in self.repo.conn.execute("SELECT region, cnt FROM _ov_regions").fetchall():
            code = (r["region"] or "").strip()
            label = region_group_label(code)
            bucket = groups.setdefault(label, {"group": label, "count": 0, "regions": []})
            bucket["count"] += int(r["cnt"] or 0)
            if code:
                bucket["regions"].append(
                    {
                        "value": code,
                        "label": region_cn_label(code),
                        "count": int(r["cnt"] or 0),
                    }
                )
        order = ["na", "eu", "apac", "latam_mea", "other"]
        return [groups[k] for k in order if k in groups]

    @staticmethod
    def _market_facets(regions_facet: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {"value": g["group"], "label": g["group"], "count": int(g.get("count") or 0)}
            for g in regions_facet
            if g.get("group")
        ]

    def _count_kpi_new(self, project_id: str, cutoff: str) -> int:
        """Scheme C new count over current _ov_enriched filter set (variants aggregate only)."""
        try:
            has_tmp = self.repo.conn.execute(
                "SELECT 1 FROM sqlite_temp_master WHERE name='_ov_enriched'"
            ).fetchone()
        except Exception:
            has_tmp = None
        if not has_tmp:
            return 0
        row = self.repo.conn.execute(
            """
            WITH site_baseline AS (
              SELECT site_id, MIN(date(first_seen_at, '+8 hours')) AS baseline_date
              FROM variants
              WHERE project_id=? AND first_seen_at IS NOT NULL AND first_seen_at != ''
              GROUP BY site_id
            )
            SELECT COUNT(*) AS n
            FROM _ov_enriched ov
            JOIN variants v ON v.id = ov.variant_id
            LEFT JOIN site_baseline sb ON sb.site_id = v.site_id
            WHERE v.first_seen_at IS NOT NULL AND v.first_seen_at >= ?
              AND sb.baseline_date IS NOT NULL
              AND date(v.first_seen_at, '+8 hours') > sb.baseline_date
            """,
            (project_id, cutoff),
        ).fetchone()
        return int(row["n"] or 0) if row else 0

    def _insight(self, project_id: str, f: QueryFilter, snap: FxSnapshot) -> dict[str, Any]:
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            has_tmp = self.repo.conn.execute(
                "SELECT 1 FROM sqlite_temp_master WHERE name='_ov_enriched'"
            ).fetchone()
        except Exception:
            has_tmp = None
        # Scope to current filter set; drop baseline-day first-seen noise (prev_price NULL + 变更).
        baseline_marks = ",".join("?" for _ in BASELINE_EVENT_RAW)
        if has_tmp:
            # Walk recent project events, then collapse same product + direction.
            raw_events = [
                dict(e)
                for e in self.repo.conn.execute(
                    f"""
                    SELECT e.event_type, e.price, e.prev_price, e.currency, e.captured_at,
                           p.title, s.brand, e.variant_id, v.product_id
                    FROM variant_events e
                    JOIN variants v ON v.id = e.variant_id
                    JOIN products p ON p.id = v.product_id
                    JOIN sites s ON s.id = e.site_id
                    WHERE e.project_id=? AND e.captured_at >= ?
                      AND EXISTS (SELECT 1 FROM _ov_enriched ov WHERE ov.variant_id = e.variant_id)
                      AND NOT (
                        e.prev_price IS NULL
                        AND e.event_type IN ({baseline_marks})
                      )
                    ORDER BY e.captured_at DESC LIMIT 80
                    """,
                    (project_id, cutoff, *BASELINE_EVENT_RAW),
                ).fetchall()
            ]
        else:
            raw_events = [
                dict(e)
                for e in self.repo.conn.execute(
                    """
                    SELECT e.event_type, e.price, e.prev_price, e.currency, e.captured_at,
                           p.title, s.brand, e.variant_id, v.product_id
                    FROM variant_events e
                    JOIN variants v ON v.id = e.variant_id
                    JOIN products p ON p.id = v.product_id
                    JOIN sites s ON s.id = e.site_id
                    WHERE e.project_id=? AND e.captured_at >= ?
                    ORDER BY e.captured_at DESC LIMIT 80
                    """,
                    (project_id, cutoff),
                ).fetchall()
            ]
        events = []
        seen: set[tuple[str, str]] = set()
        for raw in raw_events:
            item = {**raw, "event_type": event_code(raw.get("event_type"))}
            key = (str(item.get("product_id") or item.get("variant_id") or ""), str(item.get("event_type") or ""))
            if key in seen:
                continue
            seen.add(key)
            events.append(item)
            if len(events) >= 20:
                break
        brand_drops: dict[str, int] = {}
        for e in events:
            if e.get("event_type") == "price_down":
                brand_drops[e["brand"]] = brand_drops.get(e["brand"], 0) + 1
        trend: list[dict[str, Any]] = []
        if has_tmp:
            row = self.repo.conn.execute(
                "SELECT AVG(price_base) AS avg_base FROM _ov_enriched WHERE is_anomaly=0 AND price_base IS NOT NULL"
            ).fetchone()
            if row and row["avg_base"] is not None:
                today = datetime.now(timezone.utc).date().isoformat()
                trend = [{"date": today, "avg_base": round(float(row["avg_base"]), 2)}]
        else:
            values_sql, fx_args = self._fx_values_sql(snap)
            thr = int(self.policy.placeholder_usd_threshold)
            trend_sql = f"""
                WITH fx(currency, rate_to_base, rate_to_usd) AS (VALUES {values_sql})
                SELECT d.business_date AS date,
                       AVG(d.min_effective_price * fx.rate_to_base) AS avg_base
                FROM variant_daily d
                LEFT JOIN fx ON fx.currency = UPPER(COALESCE(d.currency, 'USD'))
                WHERE d.project_id=? AND d.business_date >= date('now', ?)
                  AND d.min_effective_price IS NOT NULL AND d.min_effective_price > 0
                  AND fx.rate_to_base IS NOT NULL
                  AND NOT (
                    fx.rate_to_usd IS NOT NULL
                    AND (d.min_effective_price * fx.rate_to_usd / 100.0) >= {thr}
                  )
                GROUP BY d.business_date
                ORDER BY d.business_date
            """
            trend = [
                {"date": r["date"], "avg_base": round(float(r["avg_base"] or 0), 2)}
                for r in self.repo.conn.execute(
                    trend_sql, [*fx_args, project_id, f"-{days} days"]
                ).fetchall()
            ]
        return {
            "title": "当前筛选异动",
            "events": events,
            "brand_drops": [{"brand": k, "count": v} for k, v in sorted(brand_drops.items(), key=lambda x: -x[1])],
            "daily_avg_trend": trend,
        }

    @staticmethod
    def _fx_meta(snap: FxSnapshot) -> dict[str, Any]:
        return {
            "base": snap.base,
            "as_of": snap.as_of,
            "version": snap.version,
            "source": snap.source,
            "fallback_currencies": list(getattr(snap, "fallback_currencies", None) or []),
        }

    def _project_updated_at(self, project_id: str) -> str | None:
        """Latest completed collect time for the topbar updatedAt slot.

        Prefer the newest finished job timestamp for the project. Fall back to
        the newest variant_latest.captured_at when no finished job exists.
        """
        job_row = self.repo.conn.execute(
            """
            SELECT finished_at
            FROM jobs
            WHERE project_id=?
              AND finished_at IS NOT NULL
              AND TRIM(finished_at) != ''
              AND status IN ('成功', 'partial', 'ok', 'succeeded', 'success')
            ORDER BY finished_at DESC
            LIMIT 1
            """,
            (project_id,),
        ).fetchone()
        if job_row and job_row["finished_at"]:
            return str(job_row["finished_at"])
        cap_row = self.repo.conn.execute(
            """
            SELECT MAX(captured_at) AS captured_at
            FROM variant_latest
            WHERE project_id=?
              AND captured_at IS NOT NULL
              AND TRIM(captured_at) != ''
            """,
            (project_id,),
        ).fetchone()
        if cap_row and cap_row["captured_at"]:
            return str(cap_row["captured_at"])
        return None

    @staticmethod
    def _site_domain(base_url: str) -> str:
        s = (base_url or "").strip()
        if "://" in s:
            s = s.split("://", 1)[1]
        s = s.split("/", 1)[0]
        s = s.split("@")[-1]
        if s.startswith("www."):
            s = s[4:]
        return s

    @classmethod
    def _site_label(cls, brand: str, region: str, domain: str) -> str:
        brand = (brand or "").strip()
        region = (region or "").strip()
        domain = (domain or "").strip()
        if brand and region and domain:
            return f"{brand} · {region} · {domain}"
        if brand and domain:
            return f"{brand} · {domain}"
        return domain or brand or region or ""
