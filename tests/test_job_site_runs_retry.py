from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.main import app
from app.paths import ensure_data_dirs, get_db_path
from app.worker import JobWorker, business_date_today
from collectors.registry import _REGISTRY
from models import CollectJob, PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


class _OneFailCollector:
    data_type = "price"

    def iter_pages(self, job: CollectJob):
        if "fail" in (job.base_url or ""):
            yield PageBatch(page=1, facts=[], error_message="HTTP 500 boom")
            return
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


def test_job_detail_and_retry_failed(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-retry", "retry")
    sid_ok = repo.upsert_site(
        site_id=None,
        project_id="p-retry",
        brand="OK",
        base_url="https://ok.example.com",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    sid_fail = repo.upsert_site(
        site_id=None,
        project_id="p-retry",
        brand="FAIL",
        base_url="https://fail.example.com",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    jid = repo.create_job(
        project_id="p-retry",
        data_type="price",
        status="queued",
        scope={"site_ids": [sid_ok, sid_fail], "trigger": "manual"},
    )
    conn.close()

    _REGISTRY["price"] = _OneFailCollector()
    assert JobWorker().process_one() is True

    with TestClient(app) as client:
        r = client.get(f"/api/jobs/{jid}")
        assert r.status_code == 200
        body = r.json()
        assert body["job"]["status"] == "partial"
        assert len(body["site_runs"]) == 2
        r = client.post(f"/api/jobs/{jid}/retry-failed")
        assert r.status_code == 200
        payload = r.json()
        assert payload["site_ids"] == [sid_fail]
        r = client.get("/api/projects/p-retry/sites")
        sites = {s["id"]: s for s in r.json()["sites"]}
        assert sites[sid_ok]["today_collect_status"] == "ok"
        assert sites[sid_ok]["today_collect_source"] == "job_site_run"
        assert sites[sid_fail]["today_collect_status"] == "failed"
        assert sites[sid_ok]["last_success_at"]
        assert sites[sid_ok]["today_collect_status"] != "inventory"


def _seed_site_with_daily(*, project_id: str, brand: str, business_date: str, updated_at: str) -> str:
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project(project_id, project_id)
    sid = repo.upsert_site(
        site_id=None,
        project_id=project_id,
        brand=brand,
        base_url=f"https://{brand.lower()}.example.com",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    product_id = f"prod-{sid}"
    variant_id = f"var-{sid}"
    conn.execute(
        """
        INSERT INTO products(id, project_id, site_id, handle, title, vendor, product_type, tags, featured_image, source_url, first_seen_at, updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (product_id, project_id, sid, "h", "T", "V", None, None, None, "https://x", updated_at, updated_at),
    )
    conn.execute(
        """
        INSERT INTO variants(id, project_id, site_id, product_id, source_variant_id, sku, option_values, ever_available, first_seen_at, updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (variant_id, project_id, sid, product_id, "1", "S1", None, 1, updated_at, updated_at),
    )
    conn.execute(
        """
        INSERT INTO variant_daily(
          variant_id, project_id, site_id, business_date, min_effective_price,
          compare_at_price, currency, available_any, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,?)
        """,
        (variant_id, project_id, sid, business_date, 1000, None, "USD", 1, updated_at),
    )
    conn.close()
    return sid


def test_today_inventory_and_yesterday_fallback(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    today = business_date_today()
    yesterday = (datetime.now(ZoneInfo("Asia/Shanghai")).date() - timedelta(days=1)).isoformat()
    sid_today = _seed_site_with_daily(
        project_id="p-inv-today",
        brand="TODAYINV",
        business_date=today,
        updated_at="2026-12-20T01:00:00Z",
    )
    sid_yday = _seed_site_with_daily(
        project_id="p-inv-yday",
        brand="YDAYINV",
        business_date=yesterday,
        updated_at="2026-12-19T01:00:00Z",
    )

    with TestClient(app) as client:
        today_sites = {s["id"]: s for s in client.get("/api/projects/p-inv-today/sites").json()["sites"]}
        yday_sites = {s["id"]: s for s in client.get("/api/projects/p-inv-yday/sites").json()["sites"]}

    row_today = today_sites[sid_today]
    assert row_today["today_collect_status"] == "inventory"
    assert row_today["today_collect_source"] == "inventory_evidence"
    assert row_today["last_success_at"] is None
    assert row_today["last_inventory_date"] == today
    assert row_today["today_collect_status"] != "ok"

    row_yday = yday_sites[sid_yday]
    assert row_yday["today_collect_status"] == "none"
    assert row_yday["today_collect_source"] == "none"
    assert row_yday["last_success_at"] is None
    assert row_yday["last_inventory_date"] == yesterday
    assert row_yday["last_inventory_at"]


def test_job_without_site_runs_reports_unknown_failures(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-old-job", "old")
    jid = repo.create_job(
        project_id="p-old-job",
        data_type="price",
        status="成功",
        scope={"site_ids": ["s1"], "trigger": "manual"},
    )
    repo.update_job(jid, status="成功", products_seen=10290, variants_seen=22081)
    conn.close()

    with TestClient(app) as client:
        body = client.get(f"/api/jobs/{jid}").json()
    assert body["site_runs"] == []
    assert body["job"]["failed_site_count"] is None
    assert body["job"]["ok_site_count"] is None
    assert body["site_runs_absent_code"] == "no_site_runs"
    assert "site_runs_absent_reason" not in body
    absent = body["site_runs_absent"]
    assert absent["code"] == "no_site_runs"
    assert absent["products_seen"] == 10290
    assert absent["variants_seen"] == 22081
    assert absent["failed_site_count"] is None
    assert absent["ok_site_count"] is None
    assert absent["created_at"]
