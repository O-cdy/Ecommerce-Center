from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.paths import ensure_data_dirs, get_db_path
from app.scheduler import DailyScheduler
from storage.db import connect, init_db
from storage.repository import Repository


def test_patch_invalid_profile_400(monkeypatch):
    monkeypatch.setenv("SHOP_INTEL_DISABLE_WORKER", "1")
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    conn.close()
    with TestClient(app) as client:
        r = client.patch("/api/collect-settings", json={"profile": "turbo"})
        assert r.status_code == 400
        r = client.get("/api/collect-settings")
        assert r.status_code == 200
        body = r.json()
        assert body["settings"]["profile"] == "balanced"
        assert body["settings"]["daily_hour"] == 9
        ids = {p["id"] for p in body["profiles"]}
        assert ids == {"conservative", "balanced", "smoke"}
        for p in body["profiles"]:
            assert p["label_zh"]
            assert p["label_en"]
            assert p["description_zh"]
            assert p["description_en"]


def test_scheduler_reads_db_hour():
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.update_collect_settings(daily_hour=11, daily_minute=30)
    conn.close()
    sched = DailyScheduler()
    nxt = sched._compute_next_run()
    assert nxt.hour == 11
    assert nxt.minute == 30
