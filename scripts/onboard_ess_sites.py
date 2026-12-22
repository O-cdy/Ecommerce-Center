#!/usr/bin/env python3
"""Idempotent ess 49-site onboard via API. Default dry-run; --apply-prod writes.

历史 49 站脚本，不是运行真源。运行清单以 SQLite `sites` 表为准。
禁止把现网新增站点补进本文件的硬编码列表。冷启动请用声明式 seed / 导入 API。

Protects existing probe_status=pass sites: probe job only for new / non-pass
unless --reprobe-all.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import shop_base_url
from discovery.root_domain import classify_site_url, normalize_base_url

ESS_SITES: list[tuple[str, str]] = [
    # BLUETTI 17
    ("BLUETTI", "https://www.bluettipower.com"),
    ("BLUETTI", "https://www.bluettipower.eu"),
    ("BLUETTI", "https://de.bluettipower.eu"),
    ("BLUETTI", "https://fr.bluettipower.eu"),
    ("BLUETTI", "https://es.bluettipower.eu"),
    ("BLUETTI", "https://it.bluettipower.eu"),
    ("BLUETTI", "https://ie.bluettipower.eu"),
    ("BLUETTI", "https://www.bluettipower.co.uk"),
    ("BLUETTI", "https://www.bluettipower.ca"),
    ("BLUETTI", "https://www.bluettipower.com.au"),
    ("BLUETTI", "https://www.bluetti.jp"),
    ("BLUETTI", "https://kr.bluettipower.com"),
    ("BLUETTI", "https://br.bluettipower.com"),
    ("BLUETTI", "https://cl.bluettipower.com"),
    ("BLUETTI", "https://mx.bluettipower.com"),
    ("BLUETTI", "https://ng.bluettipower.com"),
    ("BLUETTI", "https://sa.bluettipower.com"),
    # EcoFlow 17
    ("EcoFlow", "https://us.ecoflow.com"),
    ("EcoFlow", "https://eu.ecoflow.com"),
    ("EcoFlow", "https://de.ecoflow.com"),
    ("EcoFlow", "https://fr.ecoflow.com"),
    ("EcoFlow", "https://es.ecoflow.com"),
    ("EcoFlow", "https://it.ecoflow.com"),
    ("EcoFlow", "https://uk.ecoflow.com"),
    ("EcoFlow", "https://ca.ecoflow.com"),
    ("EcoFlow", "https://au.ecoflow.com"),
    ("EcoFlow", "https://jp.ecoflow.com"),
    ("EcoFlow", "https://kr.ecoflow.com"),
    ("EcoFlow", "https://br.ecoflow.com"),
    ("EcoFlow", "https://mx.ecoflow.com"),
    ("EcoFlow", "https://ph.ecoflow.com"),
    ("EcoFlow", "https://sa.ecoflow.com"),
    ("EcoFlow", "https://za.ecoflow.com"),
    ("EcoFlow", "https://ecoflow-timber.com.br"),
    # Jackery 9
    ("Jackery", "https://www.jackery.com"),
    ("Jackery", "https://de.jackery.com"),
    ("Jackery", "https://eu.jackery.com"),
    ("Jackery", "https://fr.jackery.com"),
    ("Jackery", "https://es.jackery.com"),
    ("Jackery", "https://uk.jackery.com"),
    ("Jackery", "https://ca.jackery.com"),
    ("Jackery", "https://au.jackery.com"),
    ("Jackery", "https://jackery.jp"),
    # Anker SOLIX 6
    ("Anker SOLIX", "https://us.ankersolix.com"),
    ("Anker SOLIX", "https://eu.ankersolix.com"),
    ("Anker SOLIX", "https://de.ankersolix.com"),
    ("Anker SOLIX", "https://uk.ankersolix.com"),
    ("Anker SOLIX", "https://ca.ankersolix.com"),
    ("Anker SOLIX", "https://au.ankersolix.com"),
]


def api(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:500]
        raise SystemExit(f"HTTP {e.code} {method} {path}: {detail}") from e


def wait_job(base: str, job_id: str, timeout: float = 3600.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = api(base, "GET", f"/api/jobs?limit=50")
        for j in jobs.get("jobs") or []:
            if j.get("id") == job_id:
                st = j.get("status") or ""
                if st in ("成功", "部分成功", "失败", "未执行", "partial") or st.lower() in (
                    "success",
                    "failed",
                    "partial",
                ):
                    return j
                if j.get("finished_at"):
                    return j
        time.sleep(2.0)
    raise SystemExit(f"job {job_id} timeout")


def main() -> int:
    p = argparse.ArgumentParser(
        description="历史 49 站脚本，不是运行清单来源。运行清单以 SQLite sites 表为准。"
    )
    p.add_argument("--base", default=shop_base_url())
    p.add_argument("--project", default="ess")
    p.add_argument("--apply-prod", action="store_true", help="Write to the running server DB")
    p.add_argument("--reprobe-all", action="store_true", help="Probe all sites including existing pass")
    p.add_argument("--enqueue-price", action="store_true", help="After enable, enqueue one full price job")
    p.add_argument("--discover-check", action="store_true", help="Call discover per brand root and print extras")
    args = p.parse_args()

    assert len(ESS_SITES) == 49, f"expected 49 sites, got {len(ESS_SITES)}"
    base = args.base
    pid = args.project

    health = api(base, "GET", "/api/health")
    print(f"health: {health.get('display_name')} db={health.get('db_path')}")

    projects = api(base, "GET", "/api/projects").get("projects") or []
    if not any(x.get("id") == pid for x in projects):
        print(f"project {pid} missing — will create on apply")
        if args.apply_prod:
            api(base, "POST", "/api/projects", {"id": pid, "name": "ESS"})

    existing = api(base, "GET", f"/api/projects/{pid}/sites").get("sites") or []
    by_url = {normalize_base_url(s["base_url"]): s for s in existing}
    print(f"existing sites: {len(existing)}")

    planned = [(b, normalize_base_url(u)) for b, u in ESS_SITES]
    new_urls = [u for _, u in planned if u not in by_url]
    print(f"planned: {len(planned)} · already present: {len(planned) - len(new_urls)} · new: {len(new_urls)}")

    if args.discover_check:
        roots = {
            "BLUETTI": "bluettipower.com",
            "EcoFlow": "ecoflow.com",
            "Jackery": "jackery.com",
            "Anker SOLIX": "ankersolix.com",
        }
        planned_set = {u for _, u in planned}
        for brand, root in roots.items():
            try:
                res = api(base, "POST", f"/api/projects/{pid}/sites/discover", {"brand": brand, "root_domain": root})
            except SystemExit as e:
                print(f"discover {brand}: FAILED {e}")
                continue
            cands = [normalize_base_url(c["url"]) for c in res.get("candidates") or []]
            extras = [c for c in cands if c not in planned_set]
            print(f"discover {brand}: {len(cands)} candidates · extras vs list: {len(extras)}")
            for e in extras[:20]:
                print(f"  + {e}")

    if not args.apply_prod:
        print("DRY-RUN only. Re-run with --apply-prod to write.")
        return 0

    # Batch upsert by brand
    by_brand: dict[str, list[str]] = defaultdict(list)
    for brand, url in planned:
        by_brand[brand].append(url)
    for brand, urls in by_brand.items():
        sites = []
        for u in urls:
            meta = classify_site_url(u)
            sites.append(
                {
                    "brand": brand,
                    "base_url": u,
                    "enabled": False,
                    "region": meta.region if meta else None,
                    "currency": meta.currency if meta else None,
                    "form": meta.form if meta else "独立域",
                }
            )
        api(base, "POST", f"/api/projects/{pid}/sites/batch", {"brand": brand, "sites": sites})
        print(f"batch upsert {brand}: {len(urls)}")

    sites = api(base, "GET", f"/api/projects/{pid}/sites").get("sites") or []
    by_url = {normalize_base_url(s["base_url"]): s for s in sites}

    if args.reprobe_all:
        probe_ids = [s["id"] for s in sites]
        print(f"reprobe-all: {len(probe_ids)} sites")
    else:
        probe_ids = [
            s["id"]
            for s in sites
            if normalize_base_url(s["base_url"]) in {u for _, u in planned}
            and (s.get("probe_status") or "") != "pass"
        ]
        print(f"probe new/non-pass only: {len(probe_ids)} (protect existing pass)")

    if probe_ids:
        job = api(
            base,
            "POST",
            "/api/jobs",
            {"project_id": pid, "data_type": "probe", "site_ids": probe_ids},
        )
        jid = job.get("job_id") or job.get("id")
        print(f"probe job queued: {jid}")
        if jid:
            finished = wait_job(base, jid, timeout=3600)
            print(f"probe job done: status={finished.get('status')} progress={finished.get('progress_json')}")

    sites = api(base, "GET", f"/api/projects/{pid}/sites").get("sites") or []
    pass_ids = [s["id"] for s in sites if s.get("probe_status") == "pass"]
    if pass_ids:
        en = api(
            base,
            "POST",
            f"/api/projects/{pid}/sites/batch-action",
            {"action": "enable", "site_ids": pass_ids},
        )
        print(f"enable: succeeded={len(en.get('succeeded') or [])} skipped={len(en.get('skipped') or [])}")

    sites = api(base, "GET", f"/api/projects/{pid}/sites").get("sites") or []
    report = {"pass_enabled": [], "fail": [], "pending": []}
    for s in sites:
        url = s.get("base_url")
        ps = s.get("probe_status") or "pending"
        row = {"url": url, "id": s["id"], "reason": s.get("probe_reason") or "", "enabled": bool(s.get("enabled"))}
        if ps == "pass" and s.get("enabled"):
            report["pass_enabled"].append(row)
        elif ps == "fail":
            report["fail"].append(row)
        else:
            report["pending"].append(row)

    if args.enqueue_price:
        job = api(base, "POST", "/api/jobs", {"project_id": pid, "data_type": "price"})
        print(f"price job queued: {job}")

    variants = sum(int(s.get("variant_count") or 0) for s in sites)
    print("--- onboard report ---")
    print(f"total sites: {len(sites)}")
    print(f"pass+enabled: {len(report['pass_enabled'])}")
    print(f"fail: {len(report['fail'])}")
    print(f"pending/other: {len(report['pending'])}")
    print(f"variant_count sum: {variants}")
    for f in report["fail"]:
        print(f"  FAIL {f['url']}: {f['reason'][:120]}")
    for f in report["pending"]:
        print(f"  PENDING {f['url']}: {f.get('reason','')[:80]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
