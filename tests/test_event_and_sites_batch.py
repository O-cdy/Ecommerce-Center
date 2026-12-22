"""Event codes stay bilingual at read time; site status is batched."""
from __future__ import annotations

from pathlib import Path

from analytics.event_types import event_code
from analytics.filters import QueryFilter
from analytics.query import BoardQueryService
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = Path(__file__).parent / "fixtures" / "fx" / "frankfurter_latest.json"
NOW = "2026-12-16T12:00:00Z"


def _fact(**kw) -> VariantPriceFact:
    base = dict(
        handle="delta-2",
        title="DELTA 2",
        vendor="EcoFlow",
        product_type="Portable",
        tags=["ess"],
        featured_image=None,
        variant_id="1001",
        sku="EF-D2",
        option_values={"Color": "Black"},
        price=89900,
        compare_at_price=99900,
        available=True,
        currency="USD",
        source_url="https://us.ecoflow.com/products/delta-2",
        captured_at=NOW,
        raw_payload_path="/tmp/x.json",
    )
    base.update(kw)
    return VariantPriceFact(**base)


def test_event_code_maps_chinese_history():
    assert event_code("降价") == "price_down"
    assert event_code("首次入库") == "first_seen"
    assert event_code("price_down") == "price_down"


def test_new_events_write_english_and_history_is_read_mapped(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="EcoFlow",
        base_url="https://us.ecoflow.com",
        region="US",
        enabled=True,
    )
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-16", facts=[_fact()])
    stored = conn.execute("SELECT event_type FROM variant_events").fetchone()["event_type"]
    assert stored == "new"

    conn.execute("UPDATE variant_events SET event_type='降价'")
    conn.commit()
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    svc = BoardQueryService(repo)
    vid = conn.execute("SELECT id FROM variants").fetchone()["id"]
    detail = svc.sku_detail("p1", vid, QueryFilter(days=7))
    assert detail["events"]
    assert detail["events"][0]["event_type"] == "price_down"
    leftover = conn.execute("SELECT event_type FROM variant_events").fetchone()["event_type"]
    assert leftover == "降价"


def test_site_collect_status_map_matches_per_site(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="EcoFlow",
        base_url="https://us.ecoflow.com",
        enabled=True,
    )
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-16", facts=[_fact()])
    mapped = repo.site_collect_status_map("p1", "2026-12-16")[sid]
    single = repo.site_collect_status(sid, "2026-12-16")
    for key in (
        "last_success_at",
        "today_collect_status",
        "today_collect_source",
        "last_inventory_at",
        "last_inventory_date",
    ):
        assert mapped[key] == single[key]
    idx = {row["name"] for row in conn.execute("PRAGMA index_list(variant_daily)")}
    assert "idx_daily_site_date" in idx


def test_overview_markets_use_english_codes(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="EcoFlow",
        base_url="https://us.ecoflow.com",
        region="US",
        enabled=True,
    )
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-16", facts=[_fact()])
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    svc = BoardQueryService(repo)
    ov = svc.overview("p1", QueryFilter(days=7, market="北美"))
    assert ov["facets"]["markets"]
    assert all(m["value"] in {"na", "eu", "apac", "latam_mea", "other"} for m in ov["facets"]["markets"])
