from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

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
        snap = self.fx.resolve_for_project(project_id)
        rows = self._filtered_rows(project_id, f, snap, apply_kpi=False)
        kpi = {"down": 0, "up": 0, "promo": 0, "oos": 0, "new": 0, "avg_price_base": 0, "min_price_base": 0, "max_price_base": 0}
        bases: list[float] = []
        excluded = 0
        brand_counts: dict[str, int] = {}
        site_meta: dict[str, dict[str, Any]] = {}
        for r in rows:
            if r["anomaly_flags"]:
                excluded += 1
            else:
                if r["price_base"] is not None:
                    bases.append(float(r["price_base"]))
            if r["kpi_down"]:
                kpi["down"] += 1
            if r["kpi_up"]:
                kpi["up"] += 1
            if r["is_valid_promo"]:
                kpi["promo"] += 1
            if r["kpi_oos"]:
                kpi["oos"] += 1
            if r["kpi_new"]:
                kpi["new"] += 1
            brand_counts[r["brand"]] = brand_counts.get(r["brand"], 0) + 1
            sid = r["site_id"]
            meta = site_meta.setdefault(
                sid,
                {
                    "value": sid,
                    "count": 0,
                    "brand": r.get("brand") or "",
                    "region": r.get("region") or "",
                    "domain": self._site_domain(r.get("base_url") or ""),
                    "label": "",
                },
            )
            meta["count"] += 1
            meta["label"] = self._site_label(meta["brand"], meta["region"], meta["domain"])
        if bases:
            kpi["avg_price_base"] = round(sum(bases) / len(bases), 2)
            kpi["min_price_base"] = round(min(bases), 2)
            kpi["max_price_base"] = round(max(bases), 2)
        insight = self._insight(project_id, f, snap)
        sites_facet = sorted(site_meta.values(), key=lambda s: s["label"] or s["value"])
        return {
            "kpi": kpi,
            "insight": insight,
            "facets": {
                "brands": [{"value": k, "count": v} for k, v in sorted(brand_counts.items())],
                "sites": sites_facet,
            },
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": excluded,
        }

    def skus(self, project_id: str, flt: QueryFilter) -> dict[str, Any]:
        f = flt.normalized()
        snap = self.fx.resolve_for_project(project_id)
        rows = self._filtered_rows(project_id, f, snap, apply_kpi=True)
        excluded = sum(1 for r in rows if r["anomaly_flags"])
        total = len(rows)
        rows = self._sort_rows(rows, f)
        page = rows[f.offset : f.offset + f.limit]
        skus = [self._sku_payload(r) for r in page]
        return {
            "skus": skus,
            "total": total,
            "limit": f.limit,
            "offset": f.offset,
            "fx_meta": self._fx_meta(snap),
            "excluded_anomaly_count": excluded,
        }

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

    def _filtered_rows(
        self,
        project_id: str,
        f: QueryFilter,
        snap: FxSnapshot,
        *,
        apply_kpi: bool,
    ) -> list[dict[str, Any]]:
        sql = """
            SELECT v.id AS variant_id, v.sku, v.first_seen_at, v.ever_available, v.option_values,
                   p.handle, p.title, p.featured_image, p.source_url, p.vendor,
                   s.id AS site_id, s.brand, s.region, s.base_url,
                   l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.raw_payload_path
            FROM variants v
            JOIN products p ON p.id = v.product_id
            JOIN sites s ON s.id = v.site_id
            JOIN variant_latest l ON l.variant_id = v.id
            WHERE v.project_id=?
        """
        args: list[Any] = [project_id]
        if f.site_ids:
            ph = ",".join("?" * len(f.site_ids))
            sql += f" AND s.id IN ({ph})"
            args.extend(f.site_ids)
        if f.brands:
            ph = ",".join("?" * len(f.brands))
            sql += f" AND s.brand IN ({ph})"
            args.extend(f.brands)
        if f.q:
            sql += " AND (p.title LIKE ? OR p.handle LIKE ? OR IFNULL(v.sku,'') LIKE ?)"
            qlike = f"%{f.q}%"
            args.extend([qlike, qlike, qlike])
        if f.available is True:
            sql += " AND l.available=1"
        elif f.available is False:
            sql += " AND l.available=0"
        if f.ever_available is True:
            sql += " AND v.ever_available=1"
        rows = [self._enrich_row(dict(r), snap, days=f.days) for r in self.repo.conn.execute(sql, args).fetchall()]
        out = []
        for r in rows:
            if f.promo is True and not r["is_valid_promo"]:
                continue
            if f.promo is False and r["is_valid_promo"]:
                continue
            if f.price_min_base is not None or f.price_max_base is not None:
                pb = r["price_base"]
                if pb is None:
                    continue
                if f.price_min_base is not None and pb < f.price_min_base:
                    continue
                if f.price_max_base is not None and pb > f.price_max_base:
                    continue
            if apply_kpi and f.kpi:
                if f.kpi == "down" and not r["kpi_down"]:
                    continue
                if f.kpi == "up" and not r["kpi_up"]:
                    continue
                if f.kpi == "promo" and not r["is_valid_promo"]:
                    continue
                if f.kpi == "oos" and not r["kpi_oos"]:
                    continue
                if f.kpi == "new" and not r["kpi_new"]:
                    continue
            out.append(r)
        return out

    def _enrich_row(self, row: dict[str, Any], snap: FxSnapshot, *, days: int | None) -> dict[str, Any]:
        cur = (row.get("currency") or "USD").upper()
        # rate to USD for policy threshold (snapshot may be non-USD base)
        usd_mult = rate_to_base(cur, snap) if snap.base == "USD" else self._rate_to_usd(cur, snap)
        flags = self.policy.anomaly_flags(price=row.get("price"), currency=cur, rate_to_usd=usd_mult)
        mult = rate_to_base(cur, snap)
        price = row.get("price")
        price_base = None
        if price is not None and mult is not None and not flags:
            price_base = float(Decimal(price) * mult)
        elif price is not None and mult is not None and flags:
            # still compute but mark; KPI excludes
            price_base = float(Decimal(price) * mult)
            if "placeholder_price" in flags or "zero_or_negative" in flags:
                # plan: anomaly → NULL for aggregates; keep numeric on row for display with flags
                pass
        if flags:
            # For sorting/range: null out base when anomaly
            price_base_for_sort = None
        else:
            price_base_for_sort = price_base
        compare = row.get("compare_at_price")
        valid_promo = self.policy.is_valid_promo(price=price, compare_at=compare, anomaly_flags=flags)
        delta = self._delta_native(row["variant_id"], price, cur)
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

    def _delta_native(self, variant_id: str, price: int | None, currency: str) -> int | None:
        if price is None:
            return None
        # yesterday or most recent prior daily min in same currency — never via FX
        row = self.repo.conn.execute(
            """
            SELECT min_effective_price, currency, business_date
            FROM variant_daily
            WHERE variant_id=? AND currency=? AND min_effective_price IS NOT NULL
            ORDER BY business_date DESC LIMIT 5
            """,
            (variant_id, currency),
        ).fetchall()
        if not row:
            return None
        # Prefer previous day vs latest; if only one day, no delta
        if len(row) < 2:
            # compare latest daily to current only if daily date is not today? still need prior
            return None
        prev = row[1]["min_effective_price"]
        if prev is None:
            return None
        return int(price) - int(prev)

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
        # daily avg trend in base (exclude anomalies roughly by price>0 and < threshold via policy)
        daily_rows = self.repo.conn.execute(
            """
            SELECT d.business_date, d.min_effective_price, d.currency
            FROM variant_daily d
            WHERE d.project_id=? AND d.business_date >= date('now', ?)
              AND d.min_effective_price IS NOT NULL AND d.min_effective_price > 0
            """,
            (project_id, f"-{days} days"),
        ).fetchall()
        by_date: dict[str, list[float]] = {}
        for d in daily_rows:
            mult = rate_to_base(d["currency"] or "USD", snap)
            if mult is None:
                continue
            flags = self.policy.anomaly_flags(
                price=d["min_effective_price"],
                currency=d["currency"],
                rate_to_usd=mult if snap.base == "USD" else self._rate_to_usd(d["currency"] or "USD", snap),
            )
            if flags:
                continue
            by_date.setdefault(d["business_date"], []).append(float(Decimal(d["min_effective_price"]) * mult))
        trend = [
            {"date": dt, "avg_base": round(sum(vals) / len(vals), 2)}
            for dt, vals in sorted(by_date.items())
            if vals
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
