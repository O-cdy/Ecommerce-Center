from __future__ import annotations

from models import VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


def _fact(**kwargs) -> VariantPriceFact:
    base = dict(
        handle="delta-2",
        title="DELTA 2",
        vendor="EcoFlow",
        product_type="Portable",
        tags=["ess"],
        featured_image="https://cdn.example/a.jpg",
        variant_id="1001",
        sku="EF-D2",
        option_values={"Color": "Black"},
        price=89900,
        compare_at_price=99900,
        available=True,
        currency="USD",
        source_url="https://us.ecoflow.com/products/delta-2",
        captured_at="2026-12-17T01:00:00Z",
        raw_payload_path="data/raw/p1.json.gz",
    )
    base.update(kwargs)
    return VariantPriceFact(**base)


def test_apply_price_facts_idempotent_daily_and_events(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(site_id=None, project_id="p1", brand="EcoFlow", base_url="https://us.ecoflow.com", region="US", enabled=True)

    r1 = repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-17", facts=[_fact()])
    assert r1["upserted"] == 1
    assert r1["events"] == 1

    r2 = repo.apply_price_facts(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-17",
        facts=[_fact(captured_at="2026-12-17T02:00:00Z", raw_payload_path="data/raw/p2.json.gz")],
    )
    assert r2["events"] == 0
    daily = conn.execute("SELECT min_effective_price, available_any FROM variant_daily").fetchone()
    assert daily["min_effective_price"] == 89900
    assert daily["available_any"] == 1
    assert conn.execute("SELECT COUNT(*) c FROM variant_events").fetchone()["c"] == 1


def test_daily_keeps_lowest_available_price(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(site_id=None, project_id="p1", brand="EcoFlow", base_url="https://us.ecoflow.com", enabled=True)
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-17", facts=[_fact(price=99900)])
    repo.apply_price_facts(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-17",
        facts=[_fact(price=89900, captured_at="2026-12-17T03:00:00Z")],
    )
    daily = conn.execute("SELECT min_effective_price FROM variant_daily").fetchone()
    assert daily["min_effective_price"] == 89900


def test_ever_available_persists(tmp_path):
    conn = connect(tmp_path / "t.db")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "便携储能")
    sid = repo.upsert_site(site_id=None, project_id="p1", brand="EcoFlow", base_url="https://us.ecoflow.com", enabled=True)
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-17", facts=[_fact(available=True)])
    repo.apply_price_facts(
        project_id="p1",
        site_id=sid,
        business_date="2026-12-17",
        facts=[_fact(available=False, price=89900, captured_at="2026-12-17T04:00:00Z")],
    )
    ever = conn.execute("SELECT ever_available FROM variants").fetchone()["ever_available"]
    assert ever == 1
    skus = repo.list_latest_skus("p1")
    assert skus[0]["available"] == 0
    assert skus[0]["ever_available"] == 1
