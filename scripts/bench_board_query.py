#!/usr/bin/env python3
"""Seed 20k variants in a temp DB and assert overview/skus P95 <= 250ms."""
from __future__ import annotations

import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analytics.filters import QueryFilter
from analytics.query import BoardQueryService
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = ROOT / "tests" / "fixtures" / "fx" / "frankfurter_latest.json"
N = 20_000
ROUNDS = 20
P95_LIMIT_MS = 250.0
NOW = "2026-12-16T12:00:00Z"
CURRENCIES = ["USD", "EUR", "JPY", "GBP", "CLP", "BRL"]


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
    brands = ["Anker", "BLUETTI", "EcoFlow", "Jackery"]
    site_ids = []
    for i, b in enumerate(brands):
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

    def apply_facts(indices: range, business_date: str, captured_at: str, price_fn) -> None:
        batch_size = 250
        idxs = list(indices)
        for start in range(0, len(idxs), batch_size):
            chunk = idxs[start : start + batch_size]
            by_site: dict[str, list] = {}
            for i in chunk:
                cur = CURRENCIES[i % len(CURRENCIES)]
                price = price_fn(i)
                compare = price + 500 if i % 11 == 0 and price > 0 else None
                sid = site_ids[i % len(site_ids)]
                fact = VariantPriceFact(
                    handle=f"h-{i}",
                    title=f"Item {i}",
                    variant_id=str(i),
                    sku=f"SKU-{i}",
                    source_url=f"https://bench.example.com/products/h-{i}",
                    vendor=brands[i % len(brands)],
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

    # Prior day first (so latest is not overwritten), then current day.
    apply_facts(range(min(200, N)), "2026-12-15", "2026-12-15T12:00:00Z", lambda i: 1200 + i)

    def price_today(i: int) -> int:
        if i % 500 == 0:
            return 999_999_999
        if i % 317 == 0:
            return 0
        return 1000 + (i % 9000) * 10

    apply_facts(range(N), "2026-12-16", NOW, price_today)


def time_calls(svc: BoardQueryService, cold: bool) -> tuple[list[float], list[float]]:
    ov_ms: list[float] = []
    sk_ms: list[float] = []
    flt = QueryFilter(days=30, limit=50, offset=0, sort="price", order="asc")
    for i in range(ROUNDS):
        if cold:
            from analytics.cache import invalidate

            invalidate("bench")
        t0 = time.perf_counter()
        ov = svc.overview("bench", flt)
        ov_ms.append((time.perf_counter() - t0) * 1000)
        t1 = time.perf_counter()
        sk = svc.skus("bench", flt)
        sk_ms.append((time.perf_counter() - t1) * 1000)
        assert isinstance(ov.get("kpi"), dict)
        assert isinstance(sk.get("total"), int)
    return ov_ms, sk_ms


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="si-bench-"))
    db = tmp / "bench.sqlite3"
    print(f"bench db: {db}")
    conn = connect(db)
    init_db(conn)
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-64000")
    print(f"seeding {N} variants...")
    t_seed = time.perf_counter()
    seed(conn)
    print(f"seed done in {(time.perf_counter() - t_seed):.1f}s")
    conn.execute("ANALYZE")
    repo = Repository(conn)
    svc = BoardQueryService(repo)

    print("cold run...")
    ov_c, sk_c = time_calls(svc, cold=True)
    print("warm run...")
    ov_w, sk_w = time_calls(svc, cold=False)

    def report(label: str, vals: list[float]) -> float:
        p50 = statistics.median(vals)
        p95 = _pct(vals, 95)
        print(f"  {label}: p50={p50:.1f}ms p95={p95:.1f}ms max={max(vals):.1f}ms")
        return p95

    print("results:")
    p95_ov_c = report("overview cold", ov_c)
    p95_sk_c = report("skus cold", sk_c)
    p95_ov_w = report("overview warm", ov_w)
    p95_sk_w = report("skus warm", sk_w)

    worst = max(p95_ov_c, p95_sk_c, p95_ov_w, p95_sk_w)
    conn.close()
    if worst > P95_LIMIT_MS:
        print(f"BENCH_FAIL p95={worst:.1f}ms > {P95_LIMIT_MS}")
        return 1
    print(f"BENCH_OK p95_max={worst:.1f}ms <= {P95_LIMIT_MS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
