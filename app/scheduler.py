from __future__ import annotations

import threading
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.paths import get_db_path, ensure_data_dirs
from app.site_order import interleave_by_brand
from storage.db import connect, init_db
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")
# Init-only fallback if collect_settings row is missing. Runtime reads DB.
DAILY_RUN_HOUR = 9
DAILY_RUN_MINUTE = 0


class DailyScheduler:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.next_run: str | None = None
        self.last_enqueued: str | None = None
        self.registered = False
        self._clock = None  # test hook: callable returning datetime

    def _now(self) -> datetime:
        if self._clock:
            return self._clock()
        return datetime.now(SHANGHAI)

    def _settings(self) -> dict:
        ensure_data_dirs()
        conn = connect(get_db_path())
        init_db(conn)
        repo = Repository(conn)
        try:
            return repo.get_collect_settings()
        finally:
            conn.close()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.registered = True
        self.maybe_catch_up()
        self.next_run = self._compute_next_run().isoformat()
        self._thread = threading.Thread(target=self._loop, name="si-daily-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        settings = {}
        try:
            settings = self._settings()
        except Exception:
            settings = {}
        worker_disabled = False
        try:
            import os

            v = (os.environ.get("SHOP_INTEL_DISABLE_WORKER") or "").strip().lower()
            worker_disabled = v in ("1", "true", "yes", "on")
        except Exception:
            pass
        return {
            "registered": self.registered,
            "timezone": "Asia/Shanghai",
            "next_run": self.next_run,
            "last_enqueued": self.last_enqueued,
            "daily_hour": int(settings.get("daily_hour") or DAILY_RUN_HOUR),
            "daily_minute": int(settings.get("daily_minute") or DAILY_RUN_MINUTE),
            "profile": settings.get("profile") or "balanced",
            "catch_up": settings.get("catch_up") or "once_if_missed",
            "worker_disabled": worker_disabled,
        }

    def _compute_next_run(self) -> datetime:
        settings = self._settings()
        hour = int(settings.get("daily_hour") if settings.get("daily_hour") is not None else DAILY_RUN_HOUR)
        minute = int(settings.get("daily_minute") if settings.get("daily_minute") is not None else DAILY_RUN_MINUTE)
        now = self._now()
        nxt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if nxt <= now:
            nxt = nxt + timedelta(days=1)
        return nxt

    def maybe_catch_up(self) -> bool:
        settings = self._settings()
        if (settings.get("catch_up") or "once_if_missed") != "once_if_missed":
            return False
        now = self._now()
        hour = int(settings.get("daily_hour") if settings.get("daily_hour") is not None else DAILY_RUN_HOUR)
        minute = int(settings.get("daily_minute") if settings.get("daily_minute") is not None else DAILY_RUN_MINUTE)
        planned = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now < planned:
            return False
        ensure_data_dirs()
        conn = connect(get_db_path())
        init_db(conn)
        repo = Repository(conn)
        try:
            if repo.has_daily_price_job_on(now.date().isoformat()):
                return False
        finally:
            conn.close()
        self._enqueue_daily()
        return True

    def _loop(self) -> None:
        while not self._stop.is_set():
            nxt = self._compute_next_run()
            self.next_run = nxt.isoformat()
            delay = max(1.0, (nxt - self._now()).total_seconds())
            if self._stop.wait(min(delay, 30.0)):
                break
            if self._now() >= nxt:
                self._enqueue_daily()
                # avoid double fire in same minute
                self._stop.wait(60)

    def _enqueue_daily(self) -> None:
        ensure_data_dirs()
        conn = connect(get_db_path())
        init_db(conn)
        repo = Repository(conn)
        # Sync FX before enqueue so board day-cut has a fresh quote.
        try:
            from fx.service import FxService

            FxService(repo).sync_daily(base="USD")
        except Exception:
            pass
        projects = [p for p in repo.list_projects() if p.get("enabled")]
        for p in projects:
            sites = [s for s in repo.list_sites(p["id"]) if s.get("enabled") and s.get("probe_status") == "pass"]
            if not sites:
                continue
            if repo.find_active_job(p["id"], "price"):
                continue
            ordered = interleave_by_brand(sites)
            repo.create_job(
                project_id=p["id"],
                data_type="price",
                status="queued",
                scope={"site_ids": [s["id"] for s in ordered], "trigger": "daily"},
            )
        self.last_enqueued = self._now().isoformat()
        self.next_run = self._compute_next_run().isoformat()
        conn.close()


scheduler = DailyScheduler()
