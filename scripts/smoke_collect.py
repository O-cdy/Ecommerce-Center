#!/usr/bin/env python3
"""Smoke: fixture Shopify (incl. path-prefix) full ×100 pipeline + optional live JSON collect."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import DB_PATH, RAW_DIR, ensure_data_dirs
from app.worker import JobWorker, business_date_today
from collectors.price.http import fetch_json
from collectors.price.probe import probe_shopify_ratio
from collectors.price.stream import PriceCollector
from collectors.registry import _REGISTRY
from discovery.root_domain import normalize_base_url
from scripts.fixture_shop_server import start_server
from storage.db import connect, init_db
from storage.raw_store import read_json_gz
from storage.repository import Repository


def run_pipeline(repo: Repository, project: str, sites: list[dict], max_pages: int) -> dict:
    _REGISTRY["price"] = PriceCollector(page_delay=0.05, max_pages=max_pages)
    site_ids = []
    for spec in sites:
        base = normalize_base_url(spec["base_url"])
        print(f"[site] {base}")
        sid = repo.upsert_site(
            site_id=None,
            project_id=project,
            brand=spec["brand"],
            base_url=base,
            region=spec.get("region"),
            form=spec.get("form") or "独立域",
            currency=spec.get("currency"),
            enabled=False,
        )
        result = probe_shopify_ratio(base)
        print(f"[probe] pass={result.ratio_ok} ratio={result.ratio} mode={result.collect_mode} reason={result.reason}")
        if not result.ratio_ok:
            raise SystemExit(f"probe failed for {base}: {result.reason}")
        repo.update_site_probe(
            sid,
            is_shopify=True,
            collect_mode=result.collect_mode,
            probe_status="pass",
            probe_ratio="pass",
            probe_reason=result.reason,
            enabled=True,
            currency=spec.get("currency"),
        )
        site_ids.append(sid)

    bday = business_date_today()

    def collect(label: str):
        jid = repo.create_job(
            project_id=project,
            data_type="price",
            status="queued",
            scope={"site_ids": site_ids, "trigger": label, "business_date": bday},
        )
        assert JobWorker().process_one()
        job = next(j for j in repo.list_jobs(project, limit=10) if j["id"] == jid)
        print(f"[job {label}] {job['status']} {job.get('reason')}")
        return job

    job1 = collect("smoke-1")
    gz_files = list(RAW_DIR.rglob("*.json.gz"))
    assert gz_files, "no json.gz written"
    read_json_gz(gz_files[0])
    skus = repo.list_latest_skus(project)
    assert skus, "no skus"
    events_before = repo.count_table("variant_events")
    daily_before = {
        (r["variant_id"], r["business_date"]): r["min_effective_price"]
        for r in repo.conn.execute(
            "SELECT variant_id, business_date, min_effective_price FROM variant_daily WHERE project_id=?",
            (project,),
        ).fetchall()
    }
    time.sleep(0.2)
    job2 = collect("smoke-2")
    events_after = repo.count_table("variant_events")
    assert events_after == events_before, f"events should not grow on identical recollect: {events_before}->{events_after}"
    for k, v in daily_before.items():
        row = repo.conn.execute(
            "SELECT min_effective_price FROM variant_daily WHERE variant_id=? AND business_date=?",
            k,
        ).fetchone()
        assert row is not None
        if v is not None and row["min_effective_price"] is not None:
            assert row["min_effective_price"] <= v

    # path-prefix presence
    assert any("/de" in (s["base_url"] or "") for s in (repo.get_site(i) for i in site_ids))

    return {
        "sites": len(site_ids),
        "skus": len(skus),
        "gz": len(list(RAW_DIR.rglob("*.json.gz"))),
        "job1": job1["status"],
        "job2": job2["status"],
        "sample": {"title": skus[0]["title"], "price": skus[0]["price"], "base_url": skus[0]["base_url"]},
    }


def try_live_json_collect(repo: Repository, project: str) -> dict | None:
    """Accumulate real catalog rows via products.json when .js is rate-limited."""
    live = "https://www.keychron.com"
    try:
        listing = fetch_json(live + "/products.json?limit=5")
        assert listing.get("products")
    except Exception as e:
        print(f"[live] skip products.json: {e}")
        return None
    sid = repo.upsert_site(
        site_id=None,
        project_id=project,
        brand="Keychron",
        base_url=live,
        region="US",
        form="独立域",
        currency="USD",
        enabled=True,
        is_shopify=True,
        collect_mode="products.json",
        probe_status="pass",
        probe_ratio="pass",
        probe_reason="live products.json OK; .js currently 429 on this network — re-probe later",
    )
    _REGISTRY["price"] = PriceCollector(page_delay=0.4, max_pages=2)
    jid = repo.create_job(
        project_id=project,
        data_type="price",
        status="queued",
        scope={"site_ids": [sid], "trigger": "live-json", "business_date": business_date_today()},
    )
    JobWorker().process_one()
    job = next(j for j in repo.list_jobs(project, limit=5) if j["id"] == jid)
    skus = [s for s in repo.list_latest_skus(project) if s["site_id"] == sid]
    print(f"[live] job={job['status']} skus={len(skus)} reason={job.get('reason')}")
    return {"job": job["status"], "skus": len(skus)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="smoke-ess")
    parser.add_argument("--name", default="冒烟储能")
    parser.add_argument("--max-pages", type=int, default=2)
    parser.add_argument("--skip-live", action="store_true")
    args = parser.parse_args()

    ensure_data_dirs()
    httpd = start_server("127.0.0.1", 8768)
    time.sleep(0.2)
    conn = connect(DB_PATH)
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project(args.project, args.name)

    fixture_sites = [
        {"brand": "FixtureUS", "base_url": "http://127.0.0.1:8768", "region": "US", "form": "独立域", "currency": "USD"},
        {"brand": "FixtureDE", "base_url": "http://127.0.0.1:8768/de", "region": "DE", "form": "子路径", "currency": "EUR"},
    ]
    report = run_pipeline(repo, args.project, fixture_sites, args.max_pages)
    live = None if args.skip_live else try_live_json_collect(repo, args.project)
    out = {"fixture": report, "live": live}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("SMOKE_OK")
    httpd.shutdown()
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
