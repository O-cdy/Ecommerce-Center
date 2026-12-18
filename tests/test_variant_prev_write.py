"""Write-time prev_price / delta_native: same-day recollect must not use prior latest.price."""
from __future__ import annotations

from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


def _fact(vid: str, price: int, currency: str = "USD", captured: str = "2026-12-18T10:00:00Z") -> VariantPriceFact:
    return VariantPriceFact(
        handle=f"h-{vid}",
        title=f"T {vid}",
        variant_id=vid,
        sku=f"SKU-{vid}",
        source_url=f"https://ex.example.com/p/{vid}",
        vendor="V",
        product_type="",
        tags=[],
        featured_image=None,
        option_values={},
        price=price,
        compare_at_price=None,
        available=True,
        currency=currency,
        captured_at=captured,
        raw_payload_path="/tmp/x.json",
    )


def test_same_day_recollect_keeps_prev_from_prior_daily(tmp_path):
    db = tmp_path / "t.sqlite3"
    conn = connect(db)
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="A",
        base_url="https://a.example.com",
        region="US",
        form="子域名",
        currency="USD",
        enabled=True,
        probe_status="pass",
    )
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-17",
        batch=PageBatch(page=1, facts=[_fact("1", 1000, captured="2026-12-17T12:00:00Z")]),
    )
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-18",
        batch=PageBatch(page=1, facts=[_fact("1", 1200, captured="2026-12-18T08:00:00Z")]),
    )
    row = dict(
        conn.execute(
            "SELECT price, prev_price, prev_business_date, delta_native FROM variant_latest WHERE site_id=?",
            (sid,),
        ).fetchone()
    )
    assert row["price"] == 1200
    assert row["prev_price"] == 1000
    assert row["prev_business_date"] == "2026-12-17"
    assert row["delta_native"] == 200

    # Same-day recollect at lower price: daily min drops, but prev stays Dec 17
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-18",
        batch=PageBatch(page=1, facts=[_fact("1", 900, captured="2026-12-18T16:00:00Z")]),
    )
    row2 = dict(
        conn.execute(
            "SELECT price, prev_price, prev_business_date, delta_native FROM variant_latest WHERE site_id=?",
            (sid,),
        ).fetchone()
    )
    assert row2["price"] == 900
    assert row2["prev_price"] == 1000
    assert row2["prev_business_date"] == "2026-12-17"
    assert row2["delta_native"] == -100
    # Must NOT have used the overwritten 1200 as prev
    assert row2["prev_price"] != 1200
    conn.close()
