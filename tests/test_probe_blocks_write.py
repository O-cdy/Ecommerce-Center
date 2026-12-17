from __future__ import annotations

import json
from pathlib import Path

from app.paths import DB_PATH, RAW_DIR, ensure_data_dirs
from app.worker import JobWorker
from storage.db import connect, init_db
from storage.repository import Repository


def test_failed_probe_site_does_not_get_prices(tmp_path, monkeypatch):
    ensure_data_dirs()
    # use isolated db by monkeypatching path — simpler: wipe and use real DATA with unique project
    conn = connect(DB_PATH)
    init_db(conn)
    repo = Repository(conn)
    pid = "block-probe-test"
    repo.upsert_project(pid, "阻断探测")
    sid = repo.upsert_site(
        site_id=None,
        project_id=pid,
        brand="Fake",
        base_url="https://example.invalid",
        enabled=True,
        probe_ratio="fail",
        probe_status="fail",
        is_shopify=False,
    )
    jid = repo.create_job(project_id=pid, data_type="price", status="queued", scope={"site_ids": [sid]})
    conn.close()

    w = JobWorker()
    assert w.process_one() is True

    conn = connect(DB_PATH)
    repo = Repository(conn)
    skus = repo.list_latest_skus(pid)
    job = repo.list_jobs(pid, limit=1)[0]
    assert skus == []
    assert job["status"] in ("失败", "成功")  # may be 失败 with reason
    assert "blocked" in (job.get("reason") or "") or job["status"] == "失败"
    conn.close()
