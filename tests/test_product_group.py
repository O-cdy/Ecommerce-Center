"""Product group_by + variants endpoint + variant_label on payload."""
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
NOW = "2026-12-16T12:00:00Z"


def _fact(**kw) -> VariantPriceFact:
    base = dict(
        vendor="EcoFlow",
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


def _seed_multi(tmp_path):
    conn = connect(tmp_path / "g.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", base_currency="USD", fx_mode="system")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="EcoFlow",
        base_url="https://za.example.com",
        region="ZA",
        currency="USD",
        enabled=True,
        probe_status="pass",
    )
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    title = "EcoFlow DELTA 3 Plus Solar Generator"
    facts = []
    for i, (vid, sku, opt, price) in enumerate(
        (
            ("v110", "D3P-110W-ZA", {"option1": "DELTA 3 Plus + 1x110W Panel"}, 18000),
            ("v220", "D3P-220W-ZA", {"option1": "DELTA 3 Plus + 1x220W Lightweight Solar Panel"}, 20000),
            ("v400", "D3P-400W-ZA", {"option1": "DELTA 3 Plus + 1x400W Panel"}, 23000),
        )
    ):
        facts.append(
            _fact(
                handle="ecoflow-delta-3-plus-solar-generator",
                title=title,
                variant_id=vid,
                sku=sku,
                option_values=opt,
                source_url=f"https://za.example.com/products/x?v={vid}",
                price=price,
                currency="USD",
                compare_at_price=price + 1000 if i == 1 else None,
            )
        )
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-16",
        batch=PageBatch(page=1, facts=facts),
    )
    return repo, sid


def test_skus_payload_has_variant_label(tmp_path):
    repo, _ = _seed_multi(tmp_path)
    svc = BoardQueryService(repo)
    out = svc.skus("p1", QueryFilter(days=7, limit=50))
    assert out["total"] == 3
    row = next(s for s in out["skus"] if s["sku"] == "D3P-220W-ZA")
    assert row["product_id"]
    assert "220W" in (row["variant_label"] or "")
    assert row["product_title"]


def test_search_hits_option_values(tmp_path):
    repo, _ = _seed_multi(tmp_path)
    svc = BoardQueryService(repo)
    out = svc.skus("p1", QueryFilter(days=7, q="220W Lightweight", limit=50))
    assert out["total"] >= 1
    assert any(s["sku"] == "D3P-220W-ZA" for s in out["skus"])


def test_products_grouped_and_variants(tmp_path):
    repo, _ = _seed_multi(tmp_path)
    svc = BoardQueryService(repo)
    grouped = svc.skus("p1", QueryFilter(days=7, group_by="product", limit=50))
    assert grouped["group_by"] == "product"
    assert grouped["total"] == 1
    p = grouped["products"][0]
    assert p["variant_count"] == 3
    assert p["sample_sku"]
    assert p["promo_count"] >= 0
    assert p["price_min"] is not None and p["price_max"] is not None

    kids = svc.product_variants(
        "p1",
        p["product_id"],
        QueryFilter(days=7, limit=15, q="220W"),
    )
    assert kids["total"] == 1
    assert kids["variants"][0]["sku"] == "D3P-220W-ZA"

    full = svc.product_variants("p1", p["product_id"], QueryFilter(days=7, limit=15))
    assert full["total"] == 3
