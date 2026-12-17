from __future__ import annotations

from app.paths import get_db_path, ensure_data_dirs
from app.worker import JobWorker
from storage.db import connect, init_db
from storage.repository import Repository


def test_failed_probe_site_does_not_get_prices():
    ensure_data_dirs()
    db = get_db_path()
    assert "data" not in db.parts[-2:] or db.name != "shop_intel.sqlite3" or "pytest" in str(db) or "test" in str(db)
    # Stronger: production path guard
    from pathlib import Path

    prod = Path(__file__).resolve().parents[1] / "data" / "shop_intel.sqlite3"
    assert Path(db).resolve() != prod.resolve()

    conn = connect(db)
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

    conn = connect(db)
    repo = Repository(conn)
    skus = repo.list_latest_skus(pid)
    job = repo.list_jobs(pid, limit=1)[0]
    assert skus == []
    assert "blocked" in (job.get("reason") or "") or job["status"] == "失败"
    conn.close()


def test_pending_probe_site_does_not_get_prices():
    ensure_data_dirs()
    db = get_db_path()
    conn = connect(db)
    init_db(conn)
    repo = Repository(conn)
    pid = "block-pending-test"
    repo.upsert_project(pid, "阻断 pending")
    sid = repo.upsert_site(
        site_id=None,
        project_id=pid,
        brand="PendingBrand",
        base_url="https://pending.example",
        enabled=True,
        probe_ratio="pending",
        probe_status="pending",
        is_shopify=True,
    )
    repo.create_job(project_id=pid, data_type="price", status="queued", scope={"site_ids": [sid]})
    conn.close()

    assert JobWorker().process_one() is True

    conn = connect(db)
    repo = Repository(conn)
    assert repo.list_latest_skus(pid) == []
    job = repo.list_jobs(pid, limit=1)[0]
    assert "blocked" in (job.get("reason") or "") or job["status"] == "失败"
    conn.close()
