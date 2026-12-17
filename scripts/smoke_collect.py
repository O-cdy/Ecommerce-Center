#!/usr/bin/env python3
"""Smoke: fixture ×100/meta pipeline + live 4-brand Shopify region sites (honest pending/fail)."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import get_db_path, get_raw_dir, ensure_data_dirs
from app.worker import JobWorker, business_date_today
from collectors.price.probe import probe_shopify_ratio
from collectors.price.stream import PriceCollector
from collectors.registry import _REGISTRY
from discovery.root_domain import normalize_base_url
from scripts.fixture_shop_server import start_server
from storage.db import connect, init_db
from storage.raw_store import read_json_gz
from storage.repository import Repository

LIVE_SITES = [
    {"brand": "Jackery", "base_url": "https://de.jackery.com", "region": "DE", "form": "子域名", "currency": None},
    {"brand": "Anker SOLIX", "base_url": "https://us.ankersolix.com", "region": "US", "form": "子域名", "currency": None},
    {"brand": "EcoFlow", "base_url": "https://us.ecoflow.com", "region": "US", "form": "子域名", "currency": None},
    {"brand": "BLUETTI", "base_url": "https://www.bluettipower.com", "region": "US", "form": "独立域", "currency": None},
]


def run_fixture_pipeline(repo: Repository, project: str, sites: list[dict], max_pages: int) -> dict:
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
    raw_dir = get_raw_dir()
    gz_files = list(Path(raw_dir).rglob("*.json.gz"))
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
        "gz": len(list(Path(raw_dir).rglob("*.json.gz"))),
        "job1": job1["status"],
        "job2": job2["status"],
        "sample": {"title": skus[0]["title"], "price": skus[0]["price"], "base_url": skus[0]["base_url"]},
    }


def probe_and_collect_live(repo: Repository, project: str) -> list[dict]:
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
        _REGISTRY["price"] = PriceCollector(page_delay=0.5, max_pages=1)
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
        # Snapshot latest before recollect; only forbid events when price/available unchanged.
        snap = {
            (r["site_id"], r["variant_id"]): (r["price"], r["available"], r["compare_at_price"])
            for r in repo.list_latest_skus(project)
            if r["site_id"] in pass_ids
        }
        events_before = repo.count_table("variant_events")
        jid2 = repo.create_job(
            project_id=project,
            data_type="price",
            status="queued",
            scope={"site_ids": pass_ids, "trigger": "live-pass-2", "business_date": bday},
        )
        JobWorker().process_one()
        job2 = next(j for j in repo.list_jobs(project, limit=5) if j["id"] == jid2)
        events_after = repo.count_table("variant_events")
        print(f"[live-job2] {job2['status']} events {events_before}->{events_after}")
        # Daily min never rises for unchanged business_date rows
        for (site_id, variant_id), (price, _av, _cmp) in snap.items():
            row = repo.conn.execute(
                "SELECT min_effective_price FROM variant_daily WHERE variant_id=? AND business_date=?",
                (variant_id, bday),
            ).fetchone()
            if row and row["min_effective_price"] is not None and price and price > 0:
                assert row["min_effective_price"] <= price
        # False-positive event check: events may grow only when latest actually changed
        if events_after > events_before:
            changed = 0
            for r in repo.list_latest_skus(project):
                if r["site_id"] not in pass_ids:
                    continue
                key = (r["site_id"], r["variant_id"])
                if key in snap and snap[key] != (r["price"], r["available"], r["compare_at_price"]):
                    changed += 1
            print(f"[live-job2] real latest changes observed={changed}")
            assert changed > 0, "events grew but no latest price/availability change — false positive"
        raw = get_raw_dir()
        for entry in reports:
            if entry["site_id"] in pass_ids:
                entry["job_status"] = job["status"]
                entry["collected_skus"] = len(
                    [s for s in repo.list_latest_skus(project) if s["site_id"] == entry["site_id"]]
                )
                entry["gz"] = len(list(Path(raw).rglob(f"*{entry['site_id']}*.json.gz")))
                assert entry["collected_skus"] > 0
                assert entry["gz"] > 0
    else:
        print("[live] no site reached probe pass — C7 write blocked (reported honestly)")

    forged = [r for r in reports if r["enabled"] and r["status"] != "pass"]
    if forged:
        raise SystemExit(f"C7 violation: {forged}")
    return reports


def cleanup_dirty_projects(repo: Repository) -> None:
    """Remove prior accept/smoke clutter from production DB; keep real ess project structure."""
    dirty = ("accept-ui", "smoke-ess", "block-probe-test", "block-pending-test", "p-partial", "p-fs")
    for pid in dirty:
        sites = repo.list_sites(pid) if repo.get_project(pid) else []
        for s in sites:
            sid = s["id"]
            repo.conn.execute("DELETE FROM variant_latest WHERE site_id=?", (sid,))
            repo.conn.execute("DELETE FROM variant_events WHERE site_id=?", (sid,))
            repo.conn.execute("DELETE FROM variant_daily WHERE site_id=?", (sid,))
            repo.conn.execute("DELETE FROM variants WHERE site_id=?", (sid,))
            repo.conn.execute("DELETE FROM products WHERE site_id=?", (sid,))
            repo.conn.execute("DELETE FROM sites WHERE id=?", (sid,))
        repo.conn.execute("DELETE FROM jobs WHERE project_id=?", (pid,))
        repo.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
    # Keychron forged rows
    repo.disable_unprobed_sites(brands=["Keychron"])
    print("[cleanup] dirty test projects removed")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="ess")
    parser.add_argument("--name", default="便携储能")
    parser.add_argument("--max-pages", type=int, default=1)
    parser.add_argument("--skip-live", action="store_true")
    parser.add_argument("--skip-fixture", action="store_true")
    parser.add_argument("--skip-cleanup", action="store_true")
    args = parser.parse_args()

    ensure_data_dirs()
    httpd = None
    if not args.skip_fixture:
        httpd = start_server("127.0.0.1", 8768)
        time.sleep(0.2)

    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    if not args.skip_cleanup:
        cleanup_dirty_projects(repo)
    repo.upsert_project(args.project, args.name)

    fixture = None
    if not args.skip_fixture:
        fixture_sites = [
            {"brand": "FixtureUS", "base_url": "http://127.0.0.1:8768", "region": "US", "form": "独立域", "currency": "USD"},
            {"brand": "FixtureDE", "base_url": "http://127.0.0.1:8768/de", "region": "DE", "form": "子路径", "currency": "EUR"},
        ]
        fixture = run_fixture_pipeline(repo, args.project, fixture_sites, args.max_pages)

    live = None if args.skip_live else probe_and_collect_live(repo, args.project)
    out = {"fixture": fixture, "live": live, "db": str(get_db_path())}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("SMOKE_OK")
    if httpd:
        httpd.shutdown()
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
