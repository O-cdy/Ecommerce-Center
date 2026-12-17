from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from analytics.cache import cache_get, cache_set
from analytics.cross_site import find_cross_site
from analytics.filters import QueryFilter
from analytics.policy import PricingPolicy
from fx.convert import rate_to_base
from fx.service import FxService
from fx.types import FxSnapshot
from storage.repository import Repository


class BoardQueryService:
    def __init__(self, repo: Repository, *, policy: PricingPolicy | None = None):
        self.repo = repo
        self.policy = policy or PricingPolicy()
        self.fx = FxService(repo)

    def overview(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        f = flt.normalized()
        # Disjunctive: overview ignores kpi
        f.kpi = None
        cache_key = f"{project_id}|ov|{f.days}|{','.join(f.brands or [])}|{','.join(f.site_ids or [])}|{f.q}|{f.promo}|{f.available}|{f.ever_available}|{f.price_min_base}|{f.price_max_base}"
        hit = cache_get(cache_key)
        if hit is not None:
            return hit
        snap = self.fx.resolve_for_project(project_id)
        # Overview KPI down/up from recent events (cheap); price stats via CTE without full delta window.
        cte_sql, cte_args, where_sql, where_args, _cutoff = self._enriched_cte(
            project_id, f, snap, need_delta=False
        )
        # Materialize once — avoid re-running VALUES+JOIN three times.
        # SQLite: CREATE … AS must lead; WITH attaches to the SELECT.
        self.repo.conn.execute("DROP TABLE IF EXISTS _ov_enriched")
        # cte_sql starts with "WITH ... , enriched AS (...)" — splice into CREATE AS
        cte_body = cte_sql.strip()
        if cte_body.upper().startswith("WITH"):
            create_sql = (
                f"CREATE TEMP TABLE _ov_enriched AS {cte_body} "
                f"SELECT is_anomaly, is_valid_promo, kpi_oos, kpi_new, price_base, "
                f"brand, site_id, region, base_url "
                f"FROM enriched WHERE 1=1 {where_sql}"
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
                  SUM(CASE WHEN kpi_oos=1 THEN 1 ELSE 0 END) AS oos,
                  SUM(CASE WHEN kpi_new=1 THEN 1 ELSE 0 END) AS new,
                  AVG(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS avg_price_base,
                  MIN(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS min_price_base,
                  MAX(CASE WHEN is_anomaly=0 AND price_base IS NOT NULL THEN price_base END) AS max_price_base
                FROM _ov_enriched
                """
            ).fetchone()
        )
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        # Scope event KPI to same site/brand filters when present
        ev_sql = """
            SELECT
              SUM(CASE WHEN e.event_type='降价' THEN 1 ELSE 0 END) AS down,
              SUM(CASE WHEN e.event_type='涨价' THEN 1 ELSE 0 END) AS up
            FROM variant_events e
            JOIN sites s ON s.id = e.site_id
            WHERE e.project_id=? AND e.captured_at >= ?
        """
        ev_args: list[Any] = [project_id, cutoff]
        if f.site_ids:
            ph = ",".join("?" * len(f.site_ids))
            ev_sql += f" AND e.site_id IN ({ph})"
            ev_args.extend(f.site_ids)
        if f.brands:
            ph = ",".join("?" * len(f.brands))
            ev_sql += f" AND s.brand IN ({ph})"
            ev_args.extend(f.brands)
        ev = dict(self.repo.conn.execute(ev_sql, ev_args).fetchone())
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
        kpi = {
            "down": int(ev["down"] or 0),
            "up": int(ev["up"] or 0),
            "promo": int(agg["promo"] or 0),
            "oos": int(agg["oos"] or 0),
            "new": int(agg["new"] or 0),
            "avg_price_base": round(float(agg["avg_price_base"] or 0), 2),
            "min_price_base": round(float(agg["min_price_base"] or 0), 2),
            "max_price_base": round(float(agg["max_price_base"] or 0), 2),
        }
        insight = self._insight(project_id, f, snap)
        out = {
            "kpi": kpi,
            "insight": insight,
            "facets": {"brands": brand_counts, "sites": sites_facet},
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": int(agg["excluded"] or 0),
        }
        cache_set(cache_key, out)
        return out

    def skus(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        f = flt.normalized()
        snap = self.fx.resolve_for_project(project_id)
        need_delta = f.kpi in ("down", "up") or f.sort == "delta"
        conn = self.repo.conn
        if need_delta:
            self._materialize_prev_daily(project_id)
        cte_sql, cte_args, where_sql, where_args, _cutoff = self._enriched_cte(
            project_id, f, snap, need_delta=need_delta, apply_kpi=True
        )
        # Materialize once — avoid running the enriched CTE twice (COUNT + page).
        conn.execute("DROP TABLE IF EXISTS _sku_enriched")
        cte_body = cte_sql.strip()
        create_sql = (
            f"CREATE TEMP TABLE _sku_enriched AS {cte_body} "
            f"SELECT * FROM enriched WHERE 1=1 {where_sql}"
        )
        conn.execute(create_sql, [*cte_args, *where_args])
        if need_delta:
            conn.execute("DROP TABLE IF EXISTS _sku_prev")
        count_row = dict(
            conn.execute(
                "SELECT COUNT(*) AS n, SUM(is_anomaly) AS excluded FROM _sku_enriched"
            ).fetchone()
        )
        total = int(count_row["n"] or 0)
        excluded = int(count_row["excluded"] or 0)
        order_sql = self._order_sql(f)
        page_rows = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM _sku_enriched {order_sql} LIMIT ? OFFSET ?",
                (f.limit, f.offset),
            ).fetchall()
        ]
        if not need_delta:
            self._attach_page_deltas(page_rows)
        skus = [self._sku_payload(self._row_from_sql(r)) for r in page_rows]
        return {
            "skus": skus,
            "total": total,
            "limit": f.limit,
            "offset": f.offset,
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": excluded,
        }

    def _materialize_prev_daily(self, project_id: str) -> None:
        """Prior daily price keyed by (variant_id, cur) on a 60-day slice.

        Single bounded window (rn=2) — not unbounded full-history ROW_NUMBER.
        If the project has fewer than 2 priced business_dates in-window, skip the
        window entirely (empty _sku_prev); deltas stay NULL.
        """
        conn = self.repo.conn
        conn.execute("DROP TABLE IF EXISTS _sku_prev")
        day_n = conn.execute(
            """
            SELECT COUNT(DISTINCT business_date) AS n
            FROM variant_daily
            WHERE project_id=? AND min_effective_price IS NOT NULL
              AND business_date >= date('now', '-60 days')
            """,
            (project_id,),
        ).fetchone()["n"]
        if int(day_n or 0) < 2:
            conn.execute(
                "CREATE TEMP TABLE _sku_prev (variant_id TEXT, cur TEXT, prev_price INTEGER)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS _idx_sku_prev_vk ON _sku_prev(variant_id, cur)"
            )
            return
        conn.execute(
            """
            CREATE TEMP TABLE _sku_prev AS
            SELECT variant_id, cur, prev_price FROM (
              SELECT variant_id,
                     IFNULL(currency, 'USD') AS cur,
                     min_effective_price AS prev_price,
                     ROW_NUMBER() OVER (
                       PARTITION BY variant_id, IFNULL(currency, 'USD')
                       ORDER BY business_date DESC
                     ) AS rn
              FROM variant_daily
              WHERE project_id=? AND min_effective_price IS NOT NULL
                AND business_date >= date('now', '-60 days')
            ) WHERE rn = 2
            """,
            (project_id,),
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS _idx_sku_prev_vk ON _sku_prev(variant_id, cur)"
        )

    def sku_detail(self, project_id: str, variant_id: str, flt: QueryFilter) -> dict[str, Any] | None:
        f = flt.normalized()
        snap = self.fx.resolve_for_project(project_id)
        base_row = self.repo.conn.execute(
            """
            SELECT v.id AS variant_id, v.sku, v.first_seen_at, v.ever_available, v.option_values,
                   p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                   s.id AS site_id, s.brand, s.region, s.base_url, s.currency AS site_currency,
                   l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.raw_payload_path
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
            dict(e)
            for e in self.repo.conn.execute(
                """
                SELECT event_type, price, prev_price, compare_at_price, available, currency, captured_at, detail
                FROM variant_events WHERE variant_id=? ORDER BY captured_at DESC LIMIT 100
                """,
                (variant_id,),
            ).fetchall()
        ]
        cross = find_cross_site(self.repo, project_id=project_id, variant_id=variant_id)
        for c in cross:
            mult = rate_to_base(c.get("currency") or "USD", snap)
            price = c.get("price")
            c["price_base"] = None if price is None or mult is None else float(Decimal(price) * mult)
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

        if need_delta:
            # Prefers temp _sku_prev from _materialize_prev_daily (keyed SEARCH join).
            prev_cte = ""
            prev_join = """
            LEFT JOIN _sku_prev prev
              ON prev.variant_id = v.id AND prev.cur = IFNULL(l.currency, 'USD')
            """
            prev_args: list[Any] = []
            delta_expr = "CASE WHEN l.price IS NOT NULL AND prev.prev_price IS NOT NULL THEN l.price - prev.prev_price END"
            # Compare against prev_price directly — avoid re-evaluating delta_expr 3× per row.
            kpi_down_expr = (
                "CASE WHEN l.price IS NOT NULL AND prev.prev_price IS NOT NULL "
                "AND l.price < prev.prev_price THEN 1 ELSE 0 END"
            )
            kpi_up_expr = (
                "CASE WHEN l.price IS NOT NULL AND prev.prev_price IS NOT NULL "
                "AND l.price > prev.prev_price THEN 1 ELSE 0 END"
            )
        else:
            prev_cte = ""
            prev_join = ""
            prev_args = []
            delta_expr = "NULL"
            kpi_down_expr = "0"
            kpi_up_expr = "0"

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
        if f.q:
            base_where += " AND (p.title LIKE ? OR p.handle LIKE ? OR IFNULL(v.sku,'') LIKE ?)"
            qlike = f"%{f.q}%"
            base_args.extend([qlike, qlike, qlike])
        if f.available is True:
            base_where += " AND l.available=1"
        elif f.available is False:
            base_where += " AND l.available=0"
        if f.ever_available is True:
            base_where += " AND v.ever_available=1"

        cte_sql = f"""
            WITH fx(currency, rate_to_base, rate_to_usd) AS (VALUES {values_sql})
            {prev_cte}
            , enriched AS (
              SELECT v.id AS variant_id, v.sku, v.first_seen_at, v.ever_available, v.option_values,
                     p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                     s.id AS site_id, s.brand, s.region, s.base_url,
                     l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.raw_payload_path,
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
                     CASE WHEN v.first_seen_at IS NOT NULL AND v.first_seen_at >= ? THEN 1 ELSE 0 END AS kpi_new,
                     CASE WHEN fx.rate_to_base IS NULL THEN 1 ELSE 0 END AS fx_missing
              FROM variant_latest l
              JOIN variants v ON v.id = l.variant_id
              JOIN products p ON p.id = v.product_id
              JOIN sites s ON s.id = v.site_id
              LEFT JOIN fx ON fx.currency = UPPER(COALESCE(l.currency, 'USD'))
              {prev_join}
              {base_where}
            )
        """
        cte_args: list[Any] = [*fx_args, *prev_args, cutoff, *base_args]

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
            return f"ORDER BY CASE WHEN first_seen_at IS NULL OR first_seen_at='' THEN 1 ELSE 0 END, first_seen_at {dir_}, variant_id ASC"
        dir_ = "DESC" if reverse else "ASC"
        return f"ORDER BY CASE WHEN captured_at IS NULL OR captured_at='' THEN 1 ELSE 0 END, captured_at {dir_}, variant_id ASC"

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
                kpi_new = fs >= cutoff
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
        return {
            "variant_id": r.get("variant_id"),
            "sku": r.get("sku"),
            "handle": r.get("handle"),
            "title": r.get("title"),
            "brand": r.get("brand"),
            "site_id": r.get("site_id"),
            "base_url": r.get("base_url"),
            "featured_image": r.get("featured_image"),
            "source_url": r.get("source_url"),
            "price": r.get("price"),
            "compare_at_price": r.get("compare_at_price"),
            "price_base": r.get("price_base"),
            "currency": r.get("currency"),
            "available": bool(r.get("available")),
            "ever_available": bool(r.get("ever_available")),
            "captured_at": r.get("captured_at"),
            "first_seen_at": r.get("first_seen_at"),
            "delta_native": r.get("delta_native"),
            "discount_rate": r.get("discount_rate"),
            "anomaly_flags": r.get("anomaly_flags") or [],
            "is_valid_promo": bool(r.get("is_valid_promo")),
            "fx_missing": bool(r.get("fx_missing")),
        }

    def _insight(self, project_id: str, f: QueryFilter, snap: FxSnapshot) -> dict[str, Any]:
        days = f.days or 7
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        events = [
            dict(e)
            for e in self.repo.conn.execute(
                """
                SELECT e.event_type, e.price, e.prev_price, e.currency, e.captured_at,
                       p.title, s.brand, e.variant_id
                FROM variant_events e
                JOIN variants v ON v.id = e.variant_id
                JOIN products p ON p.id = v.product_id
                JOIN sites s ON s.id = e.site_id
                WHERE e.project_id=? AND e.captured_at >= ?
                ORDER BY e.captured_at DESC LIMIT 20
                """,
                (project_id, cutoff),
            ).fetchall()
        ]
        brand_drops: dict[str, int] = {}
        for e in events:
            if e.get("event_type") == "降价":
                brand_drops[e["brand"]] = brand_drops.get(e["brand"], 0) + 1
        # Trend from already-materialized overview slice when present; else cheap 1-pass SQL.
        trend: list[dict[str, Any]] = []
        try:
            has_tmp = self.repo.conn.execute(
                "SELECT 1 FROM sqlite_temp_master WHERE name='_ov_enriched'"
            ).fetchone()
        except Exception:
            has_tmp = None
        if has_tmp:
            # Approximate trend point: current avg of non-anomaly (single point is enough for strip)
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
