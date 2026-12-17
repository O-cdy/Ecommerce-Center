#!/usr/bin/env python3
"""Smoke: isolated temp DB/raw + fixture pipeline (default). Never touches data/shop_intel.sqlite3."""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROD_DB = ROOT / "data" / "shop_intel.sqlite3"
PROD_RAW = ROOT / "data" / "raw"

LIVE_SITES = [
    {"brand": "Jackery", "base_url": "https://de.jackery.com", "region": "DE", "form": "子域名", "currency": None},
    {"brand": "Anker SOLIX", "base_url": "https://us.ankersolix.com", "region": "US", "form": "子域名", "currency": None},
    {"brand": "EcoFlow", "base_url": "https://us.ecoflow.com", "region": "US", "form": "子域名", "currency": None},
    {"brand": "BLUETTI", "base_url": "https://www.bluettipower.com", "region": "US", "form": "独立域", "currency": None},
]


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def prod_fingerprint() -> tuple[bool, int, float]:
    if not PROD_DB.exists():
        return False, 0, 0.0
    st = PROD_DB.stat()
    return True, st.st_size, st.st_mtime


def run_fixture_pipeline(repo, project: str, sites: list[dict], max_pages: int, raw_dir: Path) -> dict:
    from app.worker import JobWorker, business_date_today
    from collectors.price.probe import probe_shopify_ratio
    from collectors.price.stream import PriceCollector
    from collectors.registry import _REGISTRY
    from discovery.root_domain import normalize_base_url
    from storage.raw_store import read_json_gz

    _REGISTRY["price"] = PriceCollector(page_delay=0.05, max_pages=max_pages)
    site_ids = []
    for spec in sites:
        base = normalize_base_url(spec["base_url"])
        print(f"[fixture-site] {base}")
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
        result = probe_shopify_ratio(base, currency_hint=spec.get("currency"))
        print(
            f"[fixture-probe] status={result.status} method={result.probe_method} "
            f"currency={result.currency} reason={result.reason}"
        )
        if result.status != "pass":
            raise SystemExit(f"fixture probe must pass for {base}: {result.reason}")
        repo.update_site_probe(
            sid,
            is_shopify=True,
            collect_mode=result.collect_mode,
            probe_status="pass",
            probe_ratio="pass",
            probe_reason=result.reason,
            enabled=True,
            currency=result.currency or spec.get("currency"),
            probe_method=result.probe_method,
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
    gz_files = list(raw_dir.rglob("*.json.gz"))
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
    assert any("/de" in (s["base_url"] or "") for s in (repo.get_site(i) for i in site_ids))
    return {
        "sites": len(site_ids),
        "skus": len(skus),
        "gz": len(list(raw_dir.rglob("*.json.gz"))),
        "job1": job1["status"],
        "job2": job2["status"],
        "sample": {"title": skus[0]["title"], "price": skus[0]["price"], "base_url": skus[0]["base_url"]},
    }


def probe_and_collect_live(repo, project: str, raw_dir: Path) -> list[dict]:
    from app.worker import JobWorker, business_date_today
    from collectors.price.probe import probe_shopify_ratio
    from collectors.price.stream import PriceCollector
    from collectors.registry import _REGISTRY
    from discovery.root_domain import normalize_base_url

    reports = []
    pass_ids = []
    for spec in LIVE_SITES:
        base = normalize_base_url(spec["base_url"])
        print(f"[live-site] {base}")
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
        result = probe_shopify_ratio(base, currency_hint=spec.get("currency"))
        print(
            f"[live-probe] brand={spec['brand']} status={result.status} method={result.probe_method} "
            f"currency={result.currency} reason={result.reason}"
        )
        enabled = result.status == "pass"
        repo.update_site_probe(
            sid,
            is_shopify=result.is_shopify,
            collect_mode=result.collect_mode,
            probe_status=result.status,
            probe_ratio=result.status,
            probe_reason=result.reason,
            enabled=enabled,
            currency=result.currency,
            probe_method=result.probe_method,
        )
        entry = {
            "brand": spec["brand"],
            "base_url": base,
            "site_id": sid,
            "status": result.status,
            "method": result.probe_method,
            "currency": result.currency,
            "reason": result.reason,
            "enabled": enabled,
            "collected_skus": 0,
            "job_status": None,
            "gz": 0,
        }
        if enabled:
            pass_ids.append(sid)
        reports.append(entry)

    if pass_ids:
        _REGISTRY["price"] = PriceCollector(page_delay=0.4, max_pages=1)
        bday = business_date_today()
        jid = repo.create_job(
            project_id=project,
            data_type="price",
            status="queued",
            scope={"site_ids": pass_ids, "trigger": "live-pass", "business_date": bday},
        )
        JobWorker().process_one()
        job = next(j for j in repo.list_jobs(project, limit=5) if j["id"] == jid)
        print(f"[live-job] {job['status']} {job.get('reason')}")
        for entry in reports:
            if entry["site_id"] in pass_ids:
                entry["job_status"] = job["status"]
                entry["collected_skus"] = len(
                    [s for s in repo.list_latest_skus(project) if s["site_id"] == entry["site_id"]]
                )
                entry["gz"] = len(list(raw_dir.rglob(f"*{entry['site_id']}*.json.gz")))
    else:
        print("[live] no site reached probe pass")

    forged = [r for r in reports if r["enabled"] and r["status"] != "pass"]
    if forged:
        raise SystemExit(f"C7 violation: {forged}")
    return reports


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="smoke-ess")
    parser.add_argument("--name", default="冒烟储能")
    parser.add_argument("--max-pages", type=int, default=1)
    parser.add_argument("--live", action="store_true", help="also probe live brands into temp DB")
    parser.add_argument("--skip-fixture", action="store_true")
    args = parser.parse_args()

    before = prod_fingerprint()
    tmp = Path(tempfile.mkdtemp(prefix="si-smoke-"))
    db_path = tmp / "smoke.sqlite3"
    raw_dir = tmp / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    os.environ["SHOP_INTEL_DB_PATH"] = str(db_path)
    os.environ["SHOP_INTEL_RAW_DIR"] = str(raw_dir)

    from app.paths import ensure_data_dirs, get_db_path, get_raw_dir
    from scripts.fixture_shop_server import start_server
    from storage.db import connect, init_db
    from storage.repository import Repository

    assert Path(get_db_path()).resolve() == db_path.resolve()
    assert Path(get_raw_dir()).resolve() == raw_dir.resolve()
    assert Path(get_db_path()).resolve() != PROD_DB.resolve()
    assert not str(get_raw_dir()).startswith(str(PROD_RAW.resolve()))

    ensure_data_dirs()
    fixture_port = free_port()
    httpd = None
    if not args.skip_fixture:
        httpd = start_server("127.0.0.1", fixture_port)
        time.sleep(0.15)

    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project(args.project, args.name)

    fixture = None
    if not args.skip_fixture:
        fixture_sites = [
            {
                "brand": "FixtureUS",
                "base_url": f"http://127.0.0.1:{fixture_port}",
                "region": "US",
                "form": "独立域",
                "currency": "USD",
            },
            {
                "brand": "FixtureDE",
                "base_url": f"http://127.0.0.1:{fixture_port}/de",
                "region": "DE",
                "form": "子路径",
                "currency": "EUR",
            },
        ]
        fixture = run_fixture_pipeline(repo, args.project, fixture_sites, args.max_pages, raw_dir)

    live = probe_and_collect_live(repo, args.project, raw_dir) if args.live else None
    after = prod_fingerprint()
    if before != after:
        raise SystemExit(f"production DB changed during smoke: before={before} after={after}")

    out = {
        "fixture": fixture,
        "live": live,
        "db": str(get_db_path()),
        "raw": str(get_raw_dir()),
        "prod_db_unchanged": True,
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("SMOKE_OK")
    if httpd:
        httpd.shutdown()
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
