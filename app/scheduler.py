from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.paths import get_db_path, ensure_data_dirs
from app.site_order import interleave_by_brand
from storage.db import connect, init_db
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")


class DailyScheduler:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.next_run: str | None = None
        self.last_enqueued: str | None = None
        self.registered = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.registered = True
        self.next_run = self._compute_next_run().isoformat()
        self._thread = threading.Thread(target=self._loop, name="si-daily-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def status(self) -> dict:
        return {
            "registered": self.registered,
            "timezone": "Asia/Shanghai",
            "next_run": self.next_run,
            "last_enqueued": self.last_enqueued,
        }

    def _compute_next_run(self) -> datetime:
        now = datetime.now(SHANGHAI)
        nxt = now.replace(hour=6, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt = nxt + timedelta(days=1)
        return nxt

    def _loop(self) -> None:
        while not self._stop.is_set():
            nxt = self._compute_next_run()
            self.next_run = nxt.isoformat()
            delay = max(1.0, (nxt - datetime.now(SHANGHAI)).total_seconds())
            if self._stop.wait(min(delay, 30.0)):
                break
            if datetime.now(SHANGHAI) >= nxt:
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
            ordered = interleave_by_brand(sites)
            repo.create_job(
                project_id=p["id"],
                data_type="price",
                status="queued",
                scope={"site_ids": [s["id"] for s in ordered], "trigger": "daily"},
            )
        self.last_enqueued = datetime.now(SHANGHAI).isoformat()
        self.next_run = self._compute_next_run().isoformat()
        conn.close()


scheduler = DailyScheduler()
