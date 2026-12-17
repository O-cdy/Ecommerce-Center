from __future__ import annotations

from models import VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository


def test_delete_site_fk_safe(tmp_path):
    conn = connect(tmp_path / "del.db")
    init_db(conn)
    # Ensure FK enforcement is on (db.connect already sets it).
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    repo = Repository(conn)
    repo.upsert_project("p1", "P")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="X",
        base_url="https://example.com",
        enabled=True,
    )
    fact = VariantPriceFact(
        handle="h1",
        title="T",
        vendor="V",
        product_type=None,
        tags=None,
        featured_image=None,
        variant_id="1",
        sku="S",
        option_values=None,
        price=1000,
        compare_at_price=1200,
        available=True,
        currency="USD",
        source_url="https://example.com/products/h1",
        captured_at="2026-12-17T00:00:00Z",
        raw_payload_path="x.json.gz",
    )
    repo.apply_price_facts(project_id="p1", site_id=sid, business_date="2026-12-17", facts=[fact])
    assert repo.count_latest_skus("p1") == 1

    assert repo.delete_site(sid) is True
    assert repo.get_site(sid) is None
    assert repo.count_latest_skus("p1") == 0
    assert conn.execute("SELECT COUNT(*) c FROM products").fetchone()["c"] == 0
    assert conn.execute("SELECT COUNT(*) c FROM variants").fetchone()["c"] == 0
    assert conn.execute("SELECT COUNT(*) c FROM variant_events").fetchone()["c"] == 0
    assert conn.execute("SELECT COUNT(*) c FROM variant_daily").fetchone()["c"] == 0
    # Direct DELETE without helper would fail if children remain; ensure empty children first path works.
    sid2 = repo.upsert_site(site_id=None, project_id="p1", brand="Y", base_url="https://example.org")
    assert repo.delete_site(sid2) is True
    assert repo.delete_site("missing") is False
    conn.close()
