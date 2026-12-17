#!/usr/bin/env python3
"""Print per-brand page/product/variant counts for project ess (production DB)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import get_db_path, get_raw_dir
from storage.db import connect, init_db


def main() -> int:
    conn = connect(get_db_path())
    init_db(conn)
    sites = conn.execute(
        "SELECT id, brand, base_url, probe_status, probe_method, currency FROM sites WHERE project_id='ess' ORDER BY brand"
    ).fetchall()
    raw = Path(get_raw_dir())
    out = []
    for s in sites:
        sid = s["id"]
        products = conn.execute("SELECT COUNT(*) c FROM products WHERE site_id=?", (sid,)).fetchone()["c"]
        variants = conn.execute("SELECT COUNT(*) c FROM variants WHERE site_id=?", (sid,)).fetchone()["c"]
        latest = conn.execute("SELECT COUNT(*) c FROM variant_latest WHERE site_id=?", (sid,)).fetchone()["c"]
        gz = list(raw.rglob(f"*{sid}*.json.gz"))
        # pages ≈ gz files for that site
        pages = len(gz)
        # fixture contamination check
        titles = conn.execute(
            "SELECT COUNT(*) c FROM products WHERE site_id=? AND (handle LIKE 'delta-fixture%' OR title LIKE 'DELTA Fixture%')",
            (sid,),
        ).fetchone()["c"]
        out.append(
            {
                "brand": s["brand"],
                "base_url": s["base_url"],
                "probe_status": s["probe_status"],
                "probe_method": s["probe_method"],
                "currency": s["currency"],
                "pages_gz": pages,
                "products": products,
                "variants": variants,
                "variant_latest": latest,
                "fixture_products": titles,
            }
        )
    print(json.dumps({"db": str(get_db_path()), "sites": out}, ensure_ascii=False, indent=2))
    if any(r["fixture_products"] > 0 for r in out):
        raise SystemExit("fixture contamination detected")
    if len(out) < 4:
        raise SystemExit(f"expected 4 brands, got {len(out)}")
    for r in out:
        if r["pages_gz"] < 1 or r["products"] < 1 or r["variants"] < 1:
            raise SystemExit(f"incomplete collect: {r}")
    print("STATS_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
