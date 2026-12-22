"""Market ∩ region filter + markets facet."""
from __future__ import annotations

from pathlib import Path

from analytics.filters import QueryFilter, resolve_market_regions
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


def test_resolve_market_regions_intersect():
    regs, other = resolve_market_regions("北美", ["US", "DE"])
    assert other is False
    assert [r.upper() for r in regs] == ["US"]
    regs2, other2 = resolve_market_regions("na", None)
    assert other2 is False
    assert "US" in [r.upper() for r in regs2]
    assert "CA" in [r.upper() for r in regs2]


def test_normalized_market_only():
    n = QueryFilter(market="欧洲").normalized()
    assert n.market == "eu"
    assert n.market_other is False
    assert "DE" in [r.upper() for r in n.regions]
    assert "BE" in [r.upper() for r in n.regions]


def _seed(tmp_path):
    conn = connect(tmp_path / "m.sqlite3")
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
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily(
        "USD"
    )
    for sid, vid, price, cur in (
        (sid_us, "1", 2499, "USD"),
        (sid_de, "2", 2999, "EUR"),
    ):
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
                        price=price,
                        currency=cur,
                    )
                ],
            ),
        )
    return repo


def test_market_filters_skus_and_facets(tmp_path):
    repo = _seed(tmp_path)
    svc = BoardQueryService(repo)
    ov = svc.overview("p1", QueryFilter(days=7))
    assert "markets" in ov["facets"]
    market_vals = {m["value"] for m in ov["facets"]["markets"]}
    assert "na" in market_vals or "eu" in market_vals

    na = svc.skus("p1", QueryFilter(days=7, market="北美"))
    assert na["total"] >= 1
    assert all((s.get("region") or "").upper() in {"US", "CA", "MX"} for s in na["skus"])

    # market ∩ country: DE under na → empty
    empty = svc.skus("p1", QueryFilter(days=7, market="na", regions=["DE"]))
    assert empty["total"] == 0

    eu = svc.skus("p1", QueryFilter(days=7, market="eu", regions=["DE"]))
    assert eu["total"] >= 1
    assert all((s.get("region") or "").upper() == "DE" for s in eu["skus"])
