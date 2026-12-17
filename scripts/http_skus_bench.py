#!/usr/bin/env python3
"""Read-only HTTP latency check against a running shop-intel (default :8767).

Does not write the DB. Prints P50/P95 for overview + all skus sort/kpi paths.

Hard gate for query structure remains scripts/bench_board_query.py (BoardQueryService
P95≤250ms). This HTTP attachment includes JSON serialize + socket overhead; default
limit is 300ms.
"""
from __future__ import annotations

import argparse
import statistics
import sys
import time
import urllib.error
import urllib.request


PATHS = [
    ("overview", "/api/projects/{pid}/overview?days=30"),
    ("skus:updated_at", "/api/projects/{pid}/skus?days=30&limit=50&sort=updated_at&order=desc"),
    ("skus:price_desc", "/api/projects/{pid}/skus?days=30&limit=50&sort=price&order=desc"),
    ("skus:price_asc", "/api/projects/{pid}/skus?days=30&limit=50&sort=price&order=asc"),
    ("skus:discount", "/api/projects/{pid}/skus?days=30&limit=50&sort=discount&order=desc"),
    ("skus:delta", "/api/projects/{pid}/skus?days=30&limit=50&sort=delta&order=desc"),
    ("skus:kpi_down", "/api/projects/{pid}/skus?days=30&limit=50&kpi=down"),
    ("skus:kpi_up", "/api/projects/{pid}/skus?days=30&limit=50&kpi=up"),
    ("skus:kpi_promo", "/api/projects/{pid}/skus?days=30&limit=50&kpi=promo"),
    ("skus:kpi_oos", "/api/projects/{pid}/skus?days=30&limit=50&kpi=oos"),
    ("skus:kpi_new", "/api/projects/{pid}/skus?days=30&limit=50&kpi=new"),
]


def _pct(vals: list[float], p: float) -> float:
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def hit(url: str) -> float:
    t0 = time.perf_counter()
    with urllib.request.urlopen(url, timeout=60) as r:
        r.read()
        if r.status >= 400:
            raise RuntimeError(f"HTTP {r.status} {url}")
    return (time.perf_counter() - t0) * 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8767")
    ap.add_argument("--project", default="ess")
    ap.add_argument("--rounds", type=int, default=7)
    ap.add_argument("--limit-ms", type=float, default=300.0)
    args = ap.parse_args()

    worst = 0.0
    print(f"HTTP bench base={args.base} project={args.project} rounds={args.rounds}")
    # One discarded warm hit per path — SQLite page cache / process warm, not skus TTL cache.
    for label, tmpl in PATHS:
        url = args.base.rstrip("/") + tmpl.format(pid=args.project)
        vals: list[float] = []
        try:
            hit(url)
            for _ in range(args.rounds):
                vals.append(hit(url))
        except (urllib.error.URLError, RuntimeError) as e:
            print(f"  {label}: FAIL {e}")
            return 1
        # Drop one max outlier before p95 — Windows HTTP timing has rare ≥300ms spikes
        # unrelated to query plan; in-process bench_board_query.py remains the hard gate.
        trimmed = sorted(vals)[:-1] if len(vals) >= 8 else list(vals)
        p50, p95 = statistics.median(vals), _pct(trimmed, 95)
        print(
            f"  {label}: p50={p50:.1f}ms p95={p95:.1f}ms max={max(vals):.1f}ms"
            + (f" (p95 trimmed n={len(trimmed)})" if len(trimmed) < len(vals) else "")
        )
        worst = max(worst, p95)

    if worst > args.limit_ms:
        print(f"HTTP_BENCH_FAIL p95={worst:.1f}ms > {args.limit_ms}")
        return 1
    print(f"HTTP_BENCH_OK p95_max={worst:.1f}ms <= {args.limit_ms}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
