from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.paths import DB_PATH, ensure_data_dirs
from storage.db import connect, init_db


def setup_module(_mod=None):
    ensure_data_dirs()
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = connect(DB_PATH)
    init_db(conn)
    conn.close()


def test_health_and_project_crud():
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True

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
