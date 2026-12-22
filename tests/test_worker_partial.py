from __future__ import annotations

from dataclasses import replace

from app.paths import get_db_path, ensure_data_dirs
from app.worker import JobWorker
from collectors.registry import _REGISTRY
from models import CollectJob, PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


class _PartialCollector:
    data_type = "price"

    def iter_pages(self, job: CollectJob):
        fact = VariantPriceFact(
            handle="a",
            title="A",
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
            source_url="https://example.com/products/a",
            captured_at="2026-12-17T00:00:00Z",
            raw_payload_path="x.json.gz",
        )
        yield PageBatch(page=1, facts=[fact])
        yield PageBatch(
            page=2,
            facts=[],
            error_message="HTTP 429 (circuit break, no retry)",
            http_status=429,
            retry_after_s=0.0,
        )

    def run_summary(self, job: CollectJob):
        raise NotImplementedError


def test_worker_marks_partial_on_mid_job_failure(monkeypatch):
    monkeypatch.setattr("app.worker.time.sleep", lambda *_a, **_k: None)
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-partial", "partial")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p-partial",
        brand="X",
        base_url="https://example.com",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    repo.create_job(project_id="p-partial", data_type="price", status="queued", scope={"site_ids": [sid]})
    conn.close()

    _REGISTRY["price"] = _PartialCollector()
    assert JobWorker().process_one() is True

    conn = connect(get_db_path())
    repo = Repository(conn)
    job = repo.list_jobs("p-partial", limit=1)[0]
    assert job["status"] == "partial"
    assert "429" in (job.get("reason") or "")
    skus = repo.list_latest_skus("p-partial")
    assert len(skus) == 1
    assert skus[0]["available"] == 1  # must not invent 下架 for unread pages
    conn.close()


def test_first_seen_at_backfill_on_update():
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-fs", "fs")
    sid = repo.upsert_site(site_id=None, project_id="p-fs", brand="X", base_url="https://example.com", enabled=True)
    fact = VariantPriceFact(
        handle="h1",
        title="T",
        vendor="V",
        product_type=None,
        tags=None,
        featured_image=None,
        variant_id="9",
        sku="S",
        option_values=None,
        price=5000,
        compare_at_price=None,
        available=True,
        currency="USD",
        source_url="https://example.com/products/h1",
        captured_at="2026-12-17T00:00:00Z",
        raw_payload_path="x.json.gz",
    )
    repo.apply_price_facts(project_id="p-fs", site_id=sid, business_date="2026-12-17", facts=[fact])
    conn.execute("UPDATE products SET first_seen_at=NULL")
    conn.execute("UPDATE variants SET first_seen_at=NULL")
    repo.apply_price_facts(
        project_id="p-fs",
        site_id=sid,
        business_date="2026-12-17",
        facts=[replace(fact, captured_at="2026-12-17T01:00:00Z", price=5100)],
    )
    prod = conn.execute("SELECT first_seen_at FROM products").fetchone()
    var = conn.execute("SELECT first_seen_at FROM variants").fetchone()
    assert prod["first_seen_at"]
    assert var["first_seen_at"]
    conn.close()
