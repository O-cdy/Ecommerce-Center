from __future__ import annotations

import threading
import time

from fastapi.testclient import TestClient

from app.main import app
from app.paths import ensure_data_dirs, get_db_path
from app.worker import JobWorker, request_job_cancel, wait_job_cancel
from collectors.registry import _REGISTRY
from models import CollectJob, PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


def _seed_project(project_id: str, *, sites: int = 0) -> Repository:
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project(project_id, project_id)
    for i in range(sites):
        repo.upsert_site(
            site_id=None,
            project_id=project_id,
            brand=f"B{i}",
            base_url=f"https://b{i}.example.com",
            enabled=True,
            probe_status="pass",
            probe_ratio="pass",
            currency="USD",
        )
    return repo


def test_cancel_queued_and_terminal_409(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    repo = _seed_project("p-cancel-q")
    jid = repo.create_job(project_id="p-cancel-q", data_type="price", status="queued", scope={"site_ids": []})
    repo.conn.close()

    with TestClient(app) as client:
        r = client.post(f"/api/jobs/{jid}/cancel")
        assert r.status_code == 200
        assert r.json()["job"]["status"] == "cancelled"
        r = client.post(f"/api/jobs/{jid}/cancel")
        assert r.status_code == 409
        assert "结束" in r.json()["detail"] or "取消" in r.json()["detail"]


def test_cancel_running_then_not_overwritten(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    repo = _seed_project("p-cancel-r")
    jid = repo.create_job(project_id="p-cancel-r", data_type="price", status="queued", scope={"site_ids": []})
    assert repo.cas_job_status(jid, "queued", "running", started=True)
    repo.conn.close()

    with TestClient(app) as client:
        r = client.post(f"/api/jobs/{jid}/cancel")
        assert r.status_code == 200
        assert r.json()["job"]["status"] == "cancelling"
        r = client.post(f"/api/jobs/{jid}/cancel")
        assert r.status_code == 409

    conn = connect(get_db_path())
    repo = Repository(conn)
    JobWorker()._finalize_cancelled(repo, repo.get_job(jid))
    repo.update_job(jid, status="成功", finished=True, products_seen=1, variants_seen=1)
    job = repo.get_job(jid)
    conn.close()
    assert job["status"] == "cancelled"


def test_jobs_dedupe_409(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    repo = _seed_project("p-dedupe")
    repo.conn.close()
    with TestClient(app) as client:
        r = client.post("/api/jobs", json={"project_id": "p-dedupe", "data_type": "price"})
        assert r.status_code == 200
        r = client.post("/api/jobs", json={"project_id": "p-dedupe", "data_type": "price"})
        assert r.status_code == 409


def test_worker_recovers_cancelling(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    repo = _seed_project("p-recover")
    jid = repo.create_job(project_id="p-recover", data_type="price", status="queued", scope={"site_ids": []})
    repo.cas_job_status(jid, "queued", "running", started=True)
    repo.cas_job_status(jid, "running", "cancelling")
    repo.conn.close()

    worker = JobWorker()
    worker.start()
    try:
        conn = connect(get_db_path())
        job = Repository(conn).get_job(jid)
        conn.close()
        assert job["status"] == "cancelled"
    finally:
        worker.stop()


def test_429_wait_interrupted_by_cancel():
    job_id = "wait-cancel-job"

    def later():
        time.sleep(0.05)
        request_job_cancel(job_id)

    threading.Thread(target=later, daemon=True).start()
    started = time.monotonic()
    assert wait_job_cancel(job_id, 5.0) is True
    assert time.monotonic() - started < 1.5


class _OkCollector:
    data_type = "price"

    def iter_pages(self, job: CollectJob):
        conn = connect(get_db_path())
        repo = Repository(conn)
        repo.cas_job_status(job.job_id, "running", "cancelling")
        conn.close()
        request_job_cancel(job.job_id)
        fact = VariantPriceFact(
            handle="ok",
            title="OK",
            vendor="V",
            product_type=None,
            tags=None,
            featured_image=None,
            variant_id="1",
            sku="S1",
            option_values=None,
            price=1000,
            compare_at_price=None,
            available=True,
            currency="USD",
            source_url="https://ok.example/products/ok",
            captured_at="2026-12-19T00:00:00Z",
            raw_payload_path="x.json.gz",
        )
        yield PageBatch(page=1, facts=[fact])


def test_running_job_worker_finishes_cancelled(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    repo = _seed_project("p-run-cancel", sites=1)
    site_id = repo.list_sites("p-run-cancel")[0]["id"]
    jid = repo.create_job(
        project_id="p-run-cancel",
        data_type="price",
        status="queued",
        scope={"site_ids": [site_id], "trigger": "manual"},
    )
    repo.conn.close()
    _REGISTRY["price"] = _OkCollector()
    assert JobWorker().process_one() is True
    conn = connect(get_db_path())
    job = Repository(conn).get_job(jid)
    conn.close()
    assert job["status"] == "cancelled"


def test_project_create_conflict_and_delete(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("keep-me", "keep")
    repo.upsert_project("empty-one", "empty")
    repo.upsert_project("has-data", "data")
    repo.upsert_site(
        site_id=None,
        project_id="has-data",
        brand="X",
        base_url="https://x.example.com",
        enabled=False,
        probe_status="pending",
    )
    repo.conn.close()

    with TestClient(app) as client:
        r = client.post("/api/projects", json={"id": "keep-me", "name": "overwrite"})
        assert r.status_code == 409
        r = client.delete("/api/projects/empty-one")
        assert r.status_code == 200
        r = client.delete("/api/projects/has-data")
        assert r.status_code == 409
        r = client.delete("/api/projects/keep-me")
        assert r.status_code == 200
        r = client.delete("/api/projects/has-data")
        assert r.status_code == 409
        assert "最后" in r.json()["detail"]
        r = client.post("/api/projects", json={"id": "fresh", "name": "新项目"})
        assert r.status_code == 200



