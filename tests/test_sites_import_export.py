from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.paths import ensure_data_dirs, get_db_path
from storage.db import connect, init_db
from storage.repository import Repository


def test_sites_export_import_preserves_disabled(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-seed", "seed")
    sid_on = repo.upsert_site(
        site_id=None,
        project_id="p-seed",
        brand="On",
        base_url="https://on.example.com",
        enabled=True,
        probe_status="pass",
        currency="USD",
        region="US",
        form="独立域",
    )
    sid_off = repo.upsert_site(
        site_id=None,
        project_id="p-seed",
        brand="Off",
        base_url="https://off.example.com",
        enabled=False,
        probe_status="pass",
        currency="USD",
        region="US",
        form="独立域",
    )
    conn.close()

    with TestClient(app) as client:
        exported = client.get("/api/projects/p-seed/sites/export").json()
        assert exported["schema"] == "shop-intel.sites.v1"
        assert len(exported["sites"]) == 2
        payload = {
            "schema": "shop-intel.sites.v1",
            "project_id": "p-seed",
            "sites": [
                {
                    "brand": "Off",
                    "base_url": "https://off.example.com",
                    "region": "US",
                    "form": "独立域",
                    "currency": "USD",
                    "enabled": True,
                },
                {
                    "brand": "New",
                    "base_url": "https://new.example.com",
                    "region": "DE",
                    "form": "独立域",
                    "currency": "EUR",
                    "enabled": True,
                },
            ],
        }
        r = client.post("/api/projects/p-seed/sites/import", json=payload)
        assert r.status_code == 200
        body = r.json()
        assert body["inserted"] == 1
        again = client.post("/api/projects/p-seed/sites/import", json=payload).json()
        assert again["inserted"] == 0
        sites = {s["id"]: s for s in client.get("/api/projects/p-seed/sites").json()["sites"]}
        assert sites[sid_off]["enabled"] in (0, False)
        new_sites = [s for s in sites.values() if "new.example.com" in (s.get("base_url") or "")]
        assert new_sites and not new_sites[0]["enabled"]
        assert sites[sid_on]["enabled"] in (1, True)
