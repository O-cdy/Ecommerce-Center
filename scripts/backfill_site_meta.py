#!/usr/bin/env python3
"""Idempotent region/currency backfill for ess sites. Default dry-run; --apply-prod writes.

Does not probe, does not change enabled/probe_status, does not touch variants.
www.*.com apex → US/USD via discovery.classify_site_url (documented US home shops).
Currency from variant_latest only when the site has a single distinct currency.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import shop_base_url
from discovery.root_domain import classify_site_url, normalize_base_url


def api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=None)
    ap.add_argument("--project", default="ess")
    ap.add_argument("--apply-prod", action="store_true")
    args = ap.parse_args()
    if not args.base:
        args.base = shop_base_url()

    sites = api(args.base, "GET", f"/api/projects/{args.project}/sites").get("sites") or []
    print(f"sites={len(sites)} apply={args.apply_prod}")

    # Direct DB read for multi-currency check when applying via API patch only region/currency
    # Prefer API-only: get currency distribution via a small local open if SHOP_INTEL_DB not forced.
    from app.paths import get_db_path
    from storage.db import connect, init_db

    conn = connect(get_db_path())
    init_db(conn)

    updated = 0
    skipped_multi = []
    for s in sites:
        sid = s["id"]
        url = normalize_base_url(s["base_url"])
        meta = classify_site_url(url)
        region = meta.region if meta else None
        form = meta.form if meta else s.get("form")
        cur_rows = conn.execute(
            "SELECT DISTINCT currency FROM variant_latest WHERE site_id=? AND currency IS NOT NULL AND currency!=''",
            (sid,),
        ).fetchall()
        currencies = [r["currency"] for r in cur_rows]
        currency = None
        if len(currencies) == 1:
            currency = currencies[0]
        elif len(currencies) > 1:
            skipped_multi.append((url, currencies))

        need_region = region and not (s.get("region") or "").strip()
        need_currency = currency and not (s.get("currency") or "").strip()
        if not need_region and not need_currency:
            continue
        print(
            f"  {url}: region {s.get('region')!r}->{region!r} currency {s.get('currency')!r}->{currency!r}"
        )
        if not args.apply_prod:
            updated += 1
            continue
        patch: dict = {}
        if need_region:
            patch["region"] = region
        if need_currency:
            patch["currency"] = currency
        if form and need_region:
            patch["form"] = form
        api(args.base, "PATCH", f"/api/projects/{args.project}/sites/{sid}", patch)
        updated += 1

    conn.close()
    print(f"would_update_or_updated={updated}")
    for u, curs in skipped_multi:
        print(f"SKIP multi-currency {u}: {curs}")
    if not args.apply_prod:
        print("DRY-RUN only. Re-run with --apply-prod to write.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
