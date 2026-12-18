#!/usr/bin/env python3
"""Seed multi-site 20k variants and assert skus/overview paths P95 <= 250ms.

Default: 2 daily days. --days 30 seeds 30 prior days (write-time prev still O(1) lookup).
No private PRAGMA overrides (uses storage.db.connect defaults).
"""
from __future__ import annotations

import argparse
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics.cache import invalidate
from analytics.filters import QueryFilter
from analytics.query import BoardQueryService
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = ROOT / "tests" / "fixtures" / "fx" / "frankfurter_latest.json"
N = 20_000
ROUNDS = 12
P95_LIMIT_MS = 250.0
CURRENCIES = ["USD", "EUR", "JPY", "GBP", "CLP", "BRL", "KRW", "MXN", "NGN", "SAR"]
BRANDS = ["Anker", "BLUETTI", "EcoFlow", "Jackery", "BrandE", "BrandF"]

PATHS: list[tuple[str, QueryFilter]] = [
    ("overview", QueryFilter(days=30, limit=50)),
    ("skus:updated_at", QueryFilter(days=30, limit=50, sort="updated_at", order="desc")),
    ("skus:price_desc", QueryFilter(days=30, limit=50, sort="price", order="desc")),
    ("skus:price_asc", QueryFilter(days=30, limit=50, sort="price", order="asc")),
    ("skus:discount", QueryFilter(days=30, limit=50, sort="discount", order="desc")),
    ("skus:delta_desc", QueryFilter(days=30, limit=50, sort="delta", order="desc")),
    ("skus:delta_asc", QueryFilter(days=30, limit=50, sort="delta", order="asc")),
    ("skus:kpi_down", QueryFilter(days=30, limit=50, kpi="down")),
    ("skus:kpi_up", QueryFilter(days=30, limit=50, kpi="up")),
    ("skus:kpi_promo", QueryFilter(days=30, limit=50, kpi="promo")),
    ("skus:kpi_oos", QueryFilter(days=30, limit=50, kpi="oos")),
    ("skus:kpi_new", QueryFilter(days=30, limit=50, kpi="new")),
]


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def seed(conn, *, day_count: int) -> None:
    repo = Repository(conn)
    repo.upsert_project("bench", "Bench 20k", base_currency="USD", fx_mode="system")
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily(
        "USD"
    )
    site_ids = []
    for i, b in enumerate(BRANDS):
        sid = repo.upsert_site(
            site_id=None,
            project_id="bench",
            brand=b,
            base_url=f"https://bench-{i}.example.com",
            region="US",
            form="独立域",
            currency="USD",
            enabled=True,
            probe_status="pass",
        )
        site_ids.append(sid)

    end = date(2026, 12, 17)
    dates = [(end - timedelta(days=day_count - 1 - i)).isoformat() for i in range(day_count)]

    def price_fn(i: int, day_idx: int) -> int:
        if i % 500 == 0:
            return 999_999_999
        if i % 317 == 0:
            return 0
        base = 1000 + (i % 9000) * 10
        return base + day_idx  # slight drift so deltas non-zero

    def apply_day(business_date: str, day_idx: int) -> None:
        captured_at = f"{business_date}T12:00:00Z"
        batch_size = 250
        for start in range(0, N, batch_size):
            by_site: dict[str, list] = {}
            for i in range(start, min(start + batch_size, N)):
                cur = CURRENCIES[i % len(CURRENCIES)]
                price = price_fn(i, day_idx)
                compare = price + 500 if i % 11 == 0 and price > 0 else None
                sid = site_ids[i % len(site_ids)]
                fact = VariantPriceFact(
                    handle=f"h-{i}",
                    title=f"Item {i}",
                    variant_id=str(i),
                    sku=f"SKU-{i}",
                    source_url=f"https://bench.example.com/products/h-{i}",
                    vendor=BRANDS[i % len(BRANDS)],
                    product_type="",
                    tags=[],
                    featured_image=None,
                    option_values={},
                    price=price,
                    compare_at_price=compare,
                    available=i % 7 != 0,
                    currency=cur,
                    captured_at=captured_at,
                    raw_payload_path="/tmp/bench.json",
                )
                by_site.setdefault(sid, []).append(fact)
            for sid, flist in by_site.items():
                repo.apply_page_batch(
                    project_id="bench",
                    site_id=sid,
                    business_date=business_date,
                    batch=PageBatch(page=1, facts=flist),
                )

    # Two real write-path days establish latest + prev_*; remaining days bulk-fill
    # variant_daily so --days 30 proves reads do not scan the prior window.
    apply_days = dates if day_count <= 2 else dates[-2:]
    for d in apply_days:
        day_idx = dates.index(d)
        apply_day(d, day_idx)
    if day_count > 2:
        prior = dates[:-2]
        id_map = {
            (r["site_id"], r["source_variant_id"]): r["id"]
            for r in conn.execute(
                "SELECT id, site_id, source_variant_id FROM variants WHERE project_id='bench'"
            )
        }
        now = "2026-12-17T12:00:00Z"
        bulk = []
        for day_idx, d in enumerate(prior):
            for i in range(N):
                sid = site_ids[i % len(site_ids)]
                cur = CURRENCIES[i % len(CURRENCIES)]
                price = price_fn(i, day_idx)
                if price <= 0:
                    continue
                vid = id_map.get((sid, str(i)))
                if not vid:
                    continue
                compare = price + 500 if i % 11 == 0 else None
                avail = 0 if i % 7 == 0 else 1
                bulk.append((vid, "bench", sid, d, price, compare, cur, avail, now))
        conn.execute("BEGIN")
        conn.executemany(
            """
            INSERT OR REPLACE INTO variant_daily(
              variant_id, project_id, site_id, business_date,
              min_effective_price, compare_at_price, currency, available_any, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            bulk,
        )
        conn.execute("COMMIT")
        print(f"bulk prior daily rows={len(bulk)}")


def time_path(svc: BoardQueryService, label: str, flt: QueryFilter, cold: bool) -> list[float]:
    ms: list[float] = []
    for _ in range(ROUNDS):
        if cold:
            invalidate("bench")
        t0 = time.perf_counter()
        if label == "overview":
            out = svc.overview("bench", flt)
            assert isinstance(out.get("kpi"), dict)
        else:
            out = svc.skus("bench", flt)
            assert isinstance(out.get("total"), int)
        ms.append((time.perf_counter() - t0) * 1000)
    return ms


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2, help="Number of daily days to seed (2 or 30)")
    args = ap.parse_args()
    day_count = max(2, int(args.days))

    tmp = Path(tempfile.mkdtemp(prefix="si-bench-"))
    db = tmp / "bench.sqlite3"
    print(f"bench db: {db}")
    conn = connect(db)
    init_db(conn)
    print(f"seeding {N} variants x {day_count} days...")
    t_seed = time.perf_counter()
    seed(conn, day_count=day_count)
    print(f"seed done in {(time.perf_counter() - t_seed):.1f}s")
    conn.execute("ANALYZE")

    # EXPLAIN: delta sort must use variant_latest.delta_native, not ranked_daily scan
    print("EXPLAIN QUERY PLAN (delta sort via write-time column):")
    for r in conn.execute(
        """
        EXPLAIN QUERY PLAN
        SELECT variant_id FROM variant_latest
        WHERE project_id='bench' AND delta_native IS NOT NULL
        ORDER BY delta_native DESC LIMIT 50
        """
    ):
        print(" ", dict(r) if hasattr(r, "keys") else r)

    svc = BoardQueryService(Repository(conn))
    worst = 0.0
    print("cold runs (cache invalidated each iter):")
    for label, flt in PATHS:
        vals = time_path(svc, label, flt, cold=True)
        p50, p95 = statistics.median(vals), _pct(vals, 95)
        print(f"  {label}: p50={p50:.1f}ms p95={p95:.1f}ms max={max(vals):.1f}ms")
        worst = max(worst, p95)

    conn.close()
    if worst > P95_LIMIT_MS:
        print(f"BENCH_FAIL p95={worst:.1f}ms > {P95_LIMIT_MS}")
        return 1
    print(f"BENCH_OK p95_max={worst:.1f}ms <= {P95_LIMIT_MS} days={day_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
