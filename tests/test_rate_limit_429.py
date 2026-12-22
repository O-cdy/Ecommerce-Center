from __future__ import annotations

from app.paths import ensure_data_dirs, get_db_path
from app.worker import JobWorker, business_date_today
from collectors.registry import _REGISTRY
from models import CollectJob, PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


def _fact(handle: str, vid: str, price: int, captured: str) -> VariantPriceFact:
    return VariantPriceFact(
        handle=handle,
        title=handle,
        vendor="V",
        product_type=None,
        tags=None,
        featured_image=None,
        variant_id=vid,
        sku=vid,
        option_values=None,
        price=price,
        compare_at_price=None,
        available=True,
        currency="USD",
        source_url=f"https://example.com/products/{handle}",
        captured_at=captured,
        raw_payload_path="x.json.gz",
    )


class _TwoSiteCollector:
    data_type = "price"
    calls: list[str] = []
    fail_a = True

    def iter_pages(self, job: CollectJob):
        type(self).calls.append(job.site_id)
        if job.site_id.endswith("A") or getattr(job, "_force", None):
            pass
        if job.base_url.endswith("/a") and type(self).fail_a:
            yield PageBatch(
                page=1,
                facts=[],
                error_message="HTTP 429",
                http_status=429,
                retry_after_s=0.0,
            )
            return
        yield PageBatch(page=1, facts=[_fact("b", "2", 2000, "2026-12-19T00:00:00Z")])

    def apply_profile(self, profile):
        return None


def test_429_does_not_block_other_site_or_copy_yesterday(monkeypatch):
    monkeypatch.setattr("app.worker.time.sleep", lambda *_a, **_k: None)
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.update_collect_settings(profile="smoke")
    repo.upsert_project("p-429", "429")
    sid_a = repo.upsert_site(
        site_id=None,
        project_id="p-429",
        brand="A",
        base_url="https://a.example.com/a",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    sid_b = repo.upsert_site(
        site_id=None,
        project_id="p-429",
        brand="B",
        base_url="https://b.example.com/b",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    yesterday = "2026-12-18"
    repo.apply_price_facts(
        project_id="p-429",
        site_id=sid_a,
        business_date=yesterday,
        facts=[_fact("old", "1", 1111, "2026-12-18T00:00:00Z")],
    )
    today = business_date_today()
    repo.create_job(
        project_id="p-429",
        data_type="price",
        status="queued",
        scope={"site_ids": [sid_a, sid_b], "business_date": today, "trigger": "manual"},
    )
    conn.close()

    _TwoSiteCollector.calls = []
    _TwoSiteCollector.fail_a = True
    _REGISTRY["price"] = _TwoSiteCollector()
    assert JobWorker().process_one() is True

    assert sid_b in _TwoSiteCollector.calls
    assert sid_a in _TwoSiteCollector.calls
    assert _TwoSiteCollector.calls.index(sid_b) >= 0

    conn = connect(get_db_path())
    repo = Repository(conn)
    job = repo.list_jobs("p-429", limit=1)[0]
    assert job["status"] in ("partial", "失败")
    assert job["products_seen"] is not None
    assert job["variants_seen"] is not None
    runs = repo.list_job_site_runs(job["id"])
    assert len(runs) == 2
    by_site = {r["site_id"]: r for r in runs}
    assert by_site[sid_b]["status"] == "ok"
    assert by_site[sid_a]["status"] == "failed"

    today_rows = conn.execute(
        "SELECT site_id, min_effective_price FROM variant_daily WHERE business_date=?",
        (today,),
    ).fetchall()
    today_sites = {r["site_id"] for r in today_rows}
    assert sid_b in today_sites
    assert sid_a not in today_sites
    y_rows = conn.execute(
        "SELECT min_effective_price FROM variant_daily WHERE site_id=? AND business_date=?",
        (sid_a, yesterday),
    ).fetchall()
    assert y_rows and int(y_rows[0]["min_effective_price"]) == 1111
    conn.close()
