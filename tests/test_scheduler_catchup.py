from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.paths import ensure_data_dirs, get_db_path
from app.scheduler import DailyScheduler
from storage.db import connect, init_db
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")


def test_catch_up_enqueues_once_after_planned_time():
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p-catch", "catch")
    repo.upsert_site(
        site_id=None,
        project_id="p-catch",
        brand="X",
        base_url="https://catch.example.com",
        enabled=True,
        probe_status="pass",
        probe_ratio="pass",
        currency="USD",
    )
    repo.update_collect_settings(daily_hour=9, daily_minute=0, catch_up="once_if_missed")
    conn.close()

    frozen = datetime.now(SHANGHAI).replace(hour=10, minute=15, second=0, microsecond=0)
    sched = DailyScheduler()
    sched._clock = lambda: frozen
    assert sched.maybe_catch_up() is True
    assert sched.maybe_catch_up() is False

    conn = connect(get_db_path())
    repo = Repository(conn)
    jobs = repo.list_jobs("p-catch", limit=10)
    daily = [j for j in jobs if '"trigger": "daily"' in (j.get("scope_json") or "")]
    assert len(daily) == 1
    conn.close()
