from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.paths import get_db_path, ensure_data_dirs
from storage.db import connect, init_db


def test_health_and_project_crud(tmp_path, monkeypatch):
    # Double-bind isolation (autouse fixture already set env).
    ensure_data_dirs()
    db = get_db_path()
    assert "shop_intel.sqlite3" not in str(db) or str(tmp_path) in str(db)
    assert Path(db).resolve() != (Path(__file__).resolve().parents[1] / "data" / "shop_intel.sqlite3").resolve()

    conn = connect(db)
    init_db(conn)
    conn.close()

    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert body["display_name"] == "Ecommerce Center"
        assert body["names"]["zh"] == "电商中心"
        assert body["names"]["en"] == "Ecommerce Center"
        log = client.get("/api/changelog")
        assert log.status_code == 200
        entries = log.json()["entries"]
        assert entries and entries[0]["title"]

        r = client.post("/api/projects", json={"id": "smoke-ess", "name": "冒烟储能"})
        assert r.status_code == 200
        r = client.get("/api/projects/smoke-ess")
        assert r.json()["name"] == "冒烟储能"

        r = client.post(
            "/api/projects/smoke-ess/sites",
            json={"brand": "Demo", "base_url": "https://www.example.com/de", "form": "子路径", "region": "DE"},
        )
        assert r.status_code == 200
        site = r.json()["site"]
        assert site["base_url"] == "https://www.example.com/de"

        r = client.get("/api/scheduler")
        assert r.status_code == 200
        assert "next_run" in r.json()
