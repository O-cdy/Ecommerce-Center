"""Scheme C: kpi_new only when first_seen shanghai-date is strictly after site baseline."""
from __future__ import annotations

from pathlib import Path

from analytics.filters import QueryFilter
from analytics.query import BoardQueryService
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = Path(__file__).parent / "fixtures" / "fx" / "frankfurter_latest.json"


def _fact(**kw) -> VariantPriceFact:
    base = dict(
        vendor="Brand",
        product_type="",
        tags=[],
        featured_image=None,
        option_values={},
        compare_at_price=None,
        available=True,
        currency="USD",
        captured_at="2026-12-18T04:00:00Z",
        raw_payload_path="/tmp/x.json",
    )
    base.update(kw)
    return VariantPriceFact(**base)


def test_scheme_c_baseline_day_not_new(tmp_path):
    conn = connect(tmp_path / "c.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", base_currency="USD", fx_mode="system")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Brand",
        base_url="https://us.example.com",
        currency="USD",
        enabled=True,
        probe_status="pass",
    )
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily(
        "USD"
    )

    # Day 1 (baseline): two variants first seen — must NOT count as kpi_new.
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-10",
        batch=PageBatch(
            page=1,
            facts=[
                _fact(
                    handle="a",
                    title="A",
                    variant_id="a1",
                    sku="A1",
                    source_url="https://us.example.com/a",
                    price=1000,
                    captured_at="2026-12-10T02:00:00Z",
                ),
                _fact(
                    handle="b",
                    title="B",
                    variant_id="b1",
                    sku="B1",
                    source_url="https://us.example.com/b",
                    price=1100,
                    captured_at="2026-12-10T02:00:00Z",
                ),
            ],
        ),
    )
    # Day 2: one true new variant after baseline.
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-17",
        batch=PageBatch(
            page=1,
            facts=[
                _fact(
                    handle="a",
                    title="A",
                    variant_id="a1",
                    sku="A1",
                    source_url="https://us.example.com/a",
                    price=1000,
                    captured_at="2026-12-17T04:00:00Z",
                ),
                _fact(
                    handle="b",
                    title="B",
                    variant_id="b1",
                    sku="B1",
                    source_url="https://us.example.com/b",
                    price=1100,
                    captured_at="2026-12-17T04:00:00Z",
                ),
                _fact(
                    handle="c",
                    title="C",
                    variant_id="c1",
                    sku="C1",
                    source_url="https://us.example.com/c",
                    price=1200,
                    captured_at="2026-12-17T04:00:00Z",
                ),
            ],
        ),
    )
    # Repository stamps first_seen_at with wall clock; pin historical dates for Scheme C.
    conn.execute(
        "UPDATE variants SET first_seen_at=? WHERE sku IN ('A1','B1')",
        ("2026-12-10T02:00:00Z",),
    )
    conn.execute(
        "UPDATE variants SET first_seen_at=? WHERE sku='C1'",
        ("2026-12-17T04:00:00Z",),
    )

    svc = BoardQueryService(repo)
    ov = svc.overview("p1", QueryFilter(days=30, limit=50))
    assert ov["kpi"]["new"] == 1

    sk = svc.skus("p1", QueryFilter(days=30, limit=50, kpi="new"))
    assert sk["total"] == 1
    assert sk["skus"][0]["sku"] == "C1"
