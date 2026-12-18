from __future__ import annotations

from app.site_order import interleave_by_brand
from storage.db import connect, init_db
from storage.repository import Repository


def test_interleave_by_brand_round_robin():
    sites = [
        {"id": "a1", "brand": "Anker"},
        {"id": "a2", "brand": "Anker"},
        {"id": "b1", "brand": "BLUETTI"},
        {"id": "e1", "brand": "EcoFlow"},
        {"id": "b2", "brand": "BLUETTI"},
    ]
    out = interleave_by_brand(sites)
    brands = [s["brand"] for s in out]
    # first three should be one of each brand in encounter order Anker, BLUETTI, EcoFlow
    assert brands[:3] == ["Anker", "BLUETTI", "EcoFlow"]
    assert brands[3:] == ["Anker", "BLUETTI"]


def test_batch_enable_skips_non_pass(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.paths import ensure_data_dirs, get_db_path
    import os

    os.environ["SHOP_INTEL_DB_PATH"] = str(tmp_path / "t.sqlite3")
    os.environ["SHOP_INTEL_RAW_DIR"] = str(tmp_path / "raw")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1")
    sid_ok = repo.upsert_site(
        site_id=None, project_id="p1", brand="A", base_url="https://ok.example.com",
        enabled=False, probe_status="pass",
    )
    sid_bad = repo.upsert_site(
        site_id=None, project_id="p1", brand="A", base_url="https://bad.example.com",
        enabled=False, probe_status="fail",
    )
    conn.close()
    with TestClient(app) as client:
        r = client.post(
            "/api/projects/p1/sites/batch-action",
            json={"action": "enable", "site_ids": [sid_ok, sid_bad]},
        )
        assert r.status_code == 200
        body = r.json()
        assert sid_ok in body["succeeded"]
        assert any(s["id"] == sid_bad for s in body["skipped"])


def test_batch_upsert_preserves_enabled_and_probe(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.paths import ensure_data_dirs, get_db_path
    import os

    os.environ["SHOP_INTEL_DB_PATH"] = str(tmp_path / "t.sqlite3")
    os.environ["SHOP_INTEL_RAW_DIR"] = str(tmp_path / "raw")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1")
    sid = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="A",
        base_url="https://ok.example.com",
        enabled=True,
        probe_status="pass",
        region="US",
        currency="USD",
    )
    conn.close()
    with TestClient(app) as client:
        r = client.post(
            "/api/projects/p1/sites/batch",
            json={
                "brand": "A",
                "sites": [{"brand": "A", "base_url": "https://ok.example.com", "enabled": False}],
            },
        )
        assert r.status_code == 200
    conn = connect(get_db_path())
    again = Repository(conn).get_site(sid)
    conn.close()
    assert again["enabled"] in (1, True)
    assert again["probe_status"] == "pass"
    assert again["region"] == "US"
    assert again["currency"] == "USD"


def test_batch_and_post_preserve_form_and_classify_new(tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.paths import ensure_data_dirs, get_db_path
    import os

    os.environ["SHOP_INTEL_DB_PATH"] = str(tmp_path / "t.sqlite3")
    os.environ["SHOP_INTEL_RAW_DIR"] = str(tmp_path / "raw")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1")
    sid_sub = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Jackery",
        base_url="https://de.jackery.com",
        region="DE",
        form="子域名",
        currency="EUR",
        enabled=True,
        probe_status="pass",
    )
    sid_root = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="J",
        base_url="https://jackery.jp",
        region="JP",
        form="根域",
        currency="JPY",
        enabled=True,
        probe_status="pass",
    )
    conn.close()
    with TestClient(app) as client:
        r = client.post(
            "/api/projects/p1/sites/batch",
            json={
                "brand": "Jackery",
                "sites": [
                    {"brand": "Jackery", "base_url": "https://de.jackery.com"},
                    {"brand": "J", "base_url": "https://jackery.jp"},
                ],
            },
        )
        assert r.status_code == 200
        r2 = client.post(
            "/api/projects/p1/sites",
            json={"brand": "BLUETTI", "base_url": "https://www.bluettipower.com"},
        )
        assert r2.status_code == 200
        created = r2.json()["site"]
        assert created["form"] in ("独立域", "根域")
        assert created["region"] == "US"
    conn = connect(get_db_path())
    repo = Repository(conn)
    sub = repo.get_site(sid_sub)
    root = repo.get_site(sid_root)
    conn.close()
    assert sub["form"] == "子域名"
    assert sub["region"] == "DE"
    assert sub["currency"] == "EUR"
    assert sub["enabled"] in (1, True)
    assert sub["probe_status"] == "pass"
    assert root["form"] == "根域"
    assert root["region"] == "JP"


def test_classify_www_com_defaults_us():
    from discovery.root_domain import classify_site_url

    bl = classify_site_url("https://www.bluettipower.com")
    assert bl is not None
    assert bl.region == "US"
    assert bl.currency == "USD"
    jk = classify_site_url("https://www.jackery.com")
    assert jk is not None
    assert jk.region == "US"
    assert jk.currency == "USD"
    de = classify_site_url("https://de.jackery.com")
    assert de is not None
    assert de.region == "DE"
    # www on ccTLD: strip www, region from TLD
    eu = classify_site_url("https://www.bluettipower.eu")
    assert eu is not None
    assert eu.region == "EU"
    uk = classify_site_url("https://www.bluettipower.co.uk")
    assert uk is not None
    assert uk.region == "UK"
    jp = classify_site_url("https://www.bluetti.jp")
    assert jp is not None
    assert jp.region == "JP"
