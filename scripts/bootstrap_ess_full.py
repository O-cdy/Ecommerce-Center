#!/usr/bin/env python3
"""Create ess + 4 live brands via HTTP API and wait for full collect jobs (production path)."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.paths import shop_base_url

BASE = shop_base_url()
PROJECT = "ess"
SITES = [
    {"brand": "Jackery", "base_url": "https://de.jackery.com", "region": "DE", "form": "子域名"},
    {"brand": "Anker SOLIX", "base_url": "https://us.ankersolix.com", "region": "US", "form": "子域名"},
    {"brand": "EcoFlow", "base_url": "https://us.ecoflow.com", "region": "US", "form": "子域名"},
    {"brand": "BLUETTI", "base_url": "https://www.bluettipower.com", "region": "US", "form": "独立域"},
]


def api(method: str, path: str, body: dict | None = None) -> Any:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def wait_job(job_id: str, timeout: float = 3600.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        jobs = api("GET", f"/api/jobs?project_id={PROJECT}&limit=50")["jobs"]
        hit = next((j for j in jobs if j["id"] == job_id), None)
        if hit and hit["status"] not in ("queued", "running"):
            return hit
        time.sleep(2.0)
    raise SystemExit(f"job timeout: {job_id}")


def main() -> int:
    health = api("GET", "/api/health")
    assert health.get("ok") is True
    api("POST", "/api/projects", {"id": PROJECT, "name": "便携储能"})
    site_ids = []
    for spec in SITES:
        created = api("POST", f"/api/projects/{PROJECT}/sites", spec)
        site = created["site"]
        sid = site["id"]
        print(f"[add] {spec['brand']} {spec['base_url']} -> {sid}")
        probe = api("POST", f"/api/projects/{PROJECT}/sites/{sid}/probe", {})
        st = probe["site"]
        print(
            f"[probe] {spec['brand']} status={st.get('probe_status')} "
            f"method={st.get('probe_method')} currency={st.get('currency')} enabled={st.get('enabled')}"
        )
        if st.get("probe_status") != "pass" or not st.get("enabled"):
            raise SystemExit(f"probe did not pass for {spec['brand']}: {st.get('probe_reason')}")
        site_ids.append(sid)

    # One job per site so page counts are attributable; no max_pages truncation in worker.
    for sid, spec in zip(site_ids, SITES):
        job = api("POST", "/api/jobs", {"project_id": PROJECT, "data_type": "price", "site_ids": [sid]})
        jid = job["job_id"]
        print(f"[job] queued {spec['brand']} {jid}")
        done = wait_job(jid)
        print(f"[job] {spec['brand']} status={done['status']} reason={done.get('reason')}")
        if done["status"] not in ("成功", "partial"):
            raise SystemExit(f"collect failed for {spec['brand']}: {done}")

    print("BOOTSTRAP_ESS_OK")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except urllib.error.URLError as e:
        raise SystemExit(f"API unreachable: {e}") from e
