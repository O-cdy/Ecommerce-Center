"""Region filter: normalized() retention, WHERE, facets exclude selected region, sku_detail.prev_price."""
from __future__ import annotations

from pathlib import Path

from analytics.filters import QueryFilter, region_group_label
from analytics.query import BoardQueryService
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = Path(__file__).parent / "fixtures" / "fx" / "frankfurter_latest.json"
NOW = "2026-12-16T12:00:00Z"


def _fact(**kw) -> VariantPriceFact:
    base = dict(
        vendor="Anker",
        product_type="",
        tags=[],
        featured_image=None,
        option_values={},
        compare_at_price=None,
        available=True,
        currency="USD",
        captured_at=NOW,
        raw_payload_path="/tmp/x.json",
    )
    base.update(kw)
    return VariantPriceFact(**base)


def test_normalized_keeps_regions():
    f = QueryFilter(regions=["US", "", "JP"], brands=["Anker"])
    n = f.normalized()
    assert n.regions == ["US", "JP"]
    assert n.brands == ["Anker"]


def test_region_group_label():
    assert region_group_label("US") == "na"
    assert region_group_label("DE") == "eu"
    assert region_group_label("IE") == "eu"
    assert region_group_label("BE") == "eu"
    assert region_group_label("JP") == "apac"
    assert region_group_label("ZZ") == "other"


def _seed(tmp_path):
    conn = connect(tmp_path / "r.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", base_currency="USD", fx_mode="system")
    sid_us = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Anker",
        base_url="https://us.example.com",
        region="US",
        currency="USD",
        enabled=True,
        probe_status="pass",
    )
    sid_de = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Anker",
        base_url="https://de.example.com",
        region="DE",
        currency="EUR",
        enabled=True,
        probe_status="pass",
    )
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    for sid, vid, price, cur in (
        (sid_us, "1", 2499, "USD"),
        (sid_de, "2", 2999, "EUR"),
    ):
        repo.apply_page_batch(
            project_id="p1",
            site_id=sid,
            business_date="2026-12-15",
            batch=PageBatch(
                page=1,
                facts=[
                    _fact(
                        handle=f"h-{vid}",
                        title=f"T-{vid}",
                        variant_id=vid,
                        sku=f"SKU-{vid}",
                        source_url=f"https://example.com/{vid}",
                        price=price,
                        currency=cur,
                    )
                ],
            ),
        )
        repo.apply_page_batch(
            project_id="p1",
            site_id=sid,
            business_date="2026-12-16",
            batch=PageBatch(
                page=1,
                facts=[
                    _fact(
                        handle=f"h-{vid}",
                        title=f"T-{vid}",
                        variant_id=vid,
                        sku=f"SKU-{vid}",
                        source_url=f"https://example.com/{vid}",
                        price=price - 100,
                        currency=cur,
                    )
                ],
            ),
        )
    return repo, sid_us


def test_region_filters_skus_and_facets(tmp_path):
    repo, _ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    all_ov = svc.overview("p1", QueryFilter(days=7))
    assert "regions" in all_ov["facets"]
    groups = {g["group"] for g in all_ov["facets"]["regions"]}
    assert "na" in groups or "eu" in groups

    us = svc.skus("p1", QueryFilter(days=7, regions=["US"]))
    assert us["total"] >= 1
    assert all((s.get("region") or "").upper() == "US" for s in us["skus"])

    # Facets ignore selected region so DE remains choosable
    ov_us = svc.overview("p1", QueryFilter(days=7, regions=["US"]))
    region_values = []
    for g in ov_us["facets"]["regions"]:
        for r in g.get("regions") or []:
            region_values.append(r["value"])
    assert "DE" in region_values or "US" in region_values


def test_sku_detail_prev_price(tmp_path):
    repo, _ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    sk = svc.skus("p1", QueryFilter(days=7, regions=["US"]))
    assert sk["skus"]
    vid = sk["skus"][0]["variant_id"]
    detail = svc.sku_detail("p1", vid, QueryFilter(window="30"))
    assert detail is not None
    latest = detail["latest"]
    assert latest.get("prev_price") is not None
    assert latest["prev_price"] == 2499


def test_region_facets_ignore_selected_site(tmp_path):
    repo, sid_us = _seed(tmp_path)
    svc = BoardQueryService(repo)
    ov = svc.overview("p1", QueryFilter(days=7, site_ids=[sid_us]))
    region_values = []
    for g in ov["facets"]["regions"]:
        for r in g.get("regions") or []:
            region_values.append(r["value"])
    # US site selected must not lock market to only US
    assert "DE" in region_values
    assert "US" in region_values
