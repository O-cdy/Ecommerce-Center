#!/usr/bin/env python3
"""Idempotent backfill of variant_latest.prev_price / prev_business_date / delta_native.

Default dry-run. --apply-prod writes production DB via SHOP_INTEL_DB_PATH or default path.
Prev = latest variant_daily row with business_date < max(daily) for that variant+currency
and min_effective_price > 0. Does not copy variant_latest.price.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import get_db_path
from storage.db import connect, init_db


def backfill(conn, *, apply: bool) -> int:
    rows = conn.execute(
        """
        SELECT l.variant_id, l.price, l.currency,
               (SELECT MAX(d.business_date) FROM variant_daily d WHERE d.variant_id=l.variant_id) AS today
        FROM variant_latest l
        """
    ).fetchall()
    updated = 0
    for r in rows:
        today = r["today"]
        if not today:
            continue
        cur = (r["currency"] or "USD").upper()
        prev = conn.execute(
            """
            SELECT min_effective_price, business_date
            FROM variant_daily
            WHERE variant_id=?
              AND UPPER(IFNULL(currency,'USD'))=?
              AND business_date < ?
              AND min_effective_price IS NOT NULL
              AND min_effective_price > 0
            ORDER BY business_date DESC
            LIMIT 1
            """,
            (r["variant_id"], cur, today),
        ).fetchone()
        if prev is None or r["price"] is None:
            prev_price = None
            prev_date = None
            delta = None
        else:
            prev_price = int(prev["min_effective_price"])
            prev_date = prev["business_date"]
            delta = int(r["price"]) - prev_price
        updated += 1
        if apply:
            conn.execute(
                """
                UPDATE variant_latest
                SET prev_price=?, prev_business_date=?, delta_native=?
                WHERE variant_id=?
                """,
                (prev_price, prev_date, delta, r["variant_id"]),
            )
    return updated


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply-prod", action="store_true")
    ap.add_argument("--db", default="")
    args = ap.parse_args()
    db = Path(args.db) if args.db else get_db_path()
    conn = connect(db)
    init_db(conn)
    n_var = conn.execute("SELECT COUNT(*) AS n FROM variants").fetchone()["n"]
    n_lat = conn.execute("SELECT COUNT(*) AS n FROM variant_latest").fetchone()["n"]
    n_prev = conn.execute(
        "SELECT COUNT(*) AS n FROM variant_latest WHERE prev_price IS NOT NULL"
    ).fetchone()["n"]
    n_excl = conn.execute(
        "SELECT COUNT(*) AS n FROM variant_latest WHERE price IS NULL OR price <= 0"
    ).fetchone()["n"]
    n_sites = conn.execute(
        "SELECT COUNT(*) AS n FROM sites WHERE enabled=1 AND probe_status='pass'"
    ).fetchone()["n"]
    print(
        f"db={db} variants={n_var} latest={n_lat} already_prev={n_prev} "
        f"zero_price={n_excl} enabled_pass={n_sites} apply={args.apply_prod}"
    )
    if args.apply_prod:
        conn.execute("BEGIN")
    try:
        n = backfill(conn, apply=args.apply_prod)
        if args.apply_prod:
            conn.execute("COMMIT")
    except Exception:
        if args.apply_prod:
            conn.execute("ROLLBACK")
        raise
    after_prev = conn.execute(
        "SELECT COUNT(*) AS n FROM variant_latest WHERE prev_price IS NOT NULL"
    ).fetchone()["n"]
    print(f"touched={n} prev_nonnull_after={after_prev}")
    if not args.apply_prod:
        print("DRY-RUN only. Re-run with --apply-prod to write.")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
