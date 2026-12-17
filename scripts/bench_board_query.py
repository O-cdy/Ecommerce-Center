#!/usr/bin/env python3
"""Seed multi-site 20k variants (2+ daily days) and assert all skus/overview paths P95 <= 250ms.

Times BoardQueryService directly (not HTTP). For live HTTP see http_skus_bench.py.
"""
from __future__ import annotations

import statistics
import sys
import tempfile
import time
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
NOW = "2026-12-17T12:00:00Z"
PRIOR = "2026-12-16T12:00:00Z"
CURRENCIES = ["USD", "EUR", "JPY", "GBP", "CLP", "BRL", "KRW", "MXN", "NGN", "SAR"]
BRANDS = ["Anker", "BLUETTI", "EcoFlow", "Jackery", "BrandE", "BrandF"]

PATHS: list[tuple[str, QueryFilter]] = [
    ("overview", QueryFilter(days=30, limit=50)),
    ("skus:updated_at", QueryFilter(days=30, limit=50, sort="updated_at", order="desc")),
    ("skus:price_desc", QueryFilter(days=30, limit=50, sort="price", order="desc")),
    ("skus:price_asc", QueryFilter(days=30, limit=50, sort="price", order="asc")),
    ("skus:discount", QueryFilter(days=30, limit=50, sort="discount", order="desc")),
    ("skus:delta", QueryFilter(days=30, limit=50, sort="delta", order="desc")),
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


def seed(conn) -> None:
    repo = Repository(conn)
    repo.upsert_project("bench", "Bench 20k", base_currency="USD", fx_mode="system")
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    site_ids = []
    for i, b in enumerate(BRANDS):
        sid = repo.upsert_site(
            site_id=None,
            project_id="bench",
            brand=b,
            base_url=f"https://bench-{i}.example.com",
            region="US",
            currency="USD",
            enabled=True,
            probe_status="pass",
        )
        site_ids.append(sid)

    def price_fn(i: int, day: str) -> int:
        if i % 500 == 0:
            return 999_999_999
        if i % 317 == 0:
            return 0
        base = 1000 + (i % 9000) * 10
        return base + (50 if day == "2026-12-16" else 0)

    def apply_day(business_date: str, captured_at: str) -> None:
        batch_size = 250
        for start in range(0, N, batch_size):
            by_site: dict[str, list] = {}
            for i in range(start, min(start + batch_size, N)):
                cur = CURRENCIES[i % len(CURRENCIES)]
                price = price_fn(i, business_date)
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

    # Prior day for ALL variants so delta paths are non-empty.
    apply_day("2026-12-16", PRIOR)
    apply_day("2026-12-17", NOW)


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
    tmp = Path(tempfile.mkdtemp(prefix="si-bench-"))
    db = tmp / "bench.sqlite3"
    print(f"bench db: {db}")
    conn = connect(db)
    init_db(conn)
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-64000")
    print(f"seeding {N} variants x 2 days...")
    t_seed = time.perf_counter()
    seed(conn)
    print(f"seed done in {(time.perf_counter() - t_seed):.1f}s")
    conn.execute("ANALYZE")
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
    print(f"BENCH_OK p95_max={worst:.1f}ms <= {P95_LIMIT_MS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
