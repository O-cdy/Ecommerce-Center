from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from api import board, fx, jobs, projects, settings, sites
from app.changelog import load_changelog
from app.autostart import detect_autostart
from app.paths import DATA_DIR, ROOT, ensure_data_dirs
from app.scheduler import scheduler
from app.worker import worker
from storage.db import connect, init_db
from storage.repository import Repository
from app.paths import get_db_path


def _load_manifest() -> dict:
    manifest = ROOT / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _load_display_name() -> str:
    return str(_load_manifest().get("display_name") or "Ecommerce Center")


def _load_names() -> dict:
    display = _load_display_name()
    raw = _load_manifest().get("names")
    names = raw if isinstance(raw, dict) else {}
    return {
        "zh": str(names.get("zh") or display).strip() or display,
        "en": str(names.get("en") or display).strip() or display,
    }


def _worker_disabled() -> bool:
    v = (os.environ.get("SHOP_INTEL_DISABLE_WORKER") or "").strip().lower()
    return v in ("1", "true", "yes", "on")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    conn.close()
    if not _worker_disabled():
        worker.start()
        scheduler.start()
    yield
    if not _worker_disabled():
        worker.stop()
        scheduler.stop()


app = FastAPI(title="Ecommerce Center", lifespan=lifespan)


@app.middleware("http")
async def no_cache_ui(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    html_routes = {"/", "/web/admin", "/web/admin/", "/web/shell", "/web/shell/", "/web/board", "/web/board/"}
    if path in html_routes or (path.startswith("/web/") and path.endswith((".html", ".js", ".css"))):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.include_router(projects.router)
app.include_router(sites.router)
app.include_router(jobs.router)
app.include_router(board.router)
app.include_router(fx.router)
app.include_router(settings.router)

web_root = ROOT / "web"


@app.get("/api/changelog")
def changelog():
    return {"ok": True, "entries": load_changelog()}


@app.get("/api/health")
def health():
    st = scheduler.status()
    return {
        "ok": True,
        "service": "shop-intel",
        "display_name": _load_display_name(),
        "names": _load_names(),
        "scheduler": {
            "registered": bool(st.get("registered")),
            "next_run": st.get("next_run"),
            "profile": st.get("profile") or "balanced",
        },
        "worker_disabled": _worker_disabled(),
        "autostart": detect_autostart(),
        "db_path": get_db_path().name,
        "db_is_production": get_db_path().resolve() == (DATA_DIR / "shop_intel.sqlite3").resolve(),
    }


@app.get("/api/scheduler")
def scheduler_status():
    return scheduler.status()


@app.get("/")
def index():
    page = web_root / "shell" / "index.html"
    if page.exists():
        return FileResponse(page)
    return HTMLResponse("<h1>Ecommerce Center</h1><p>Start web UI under /web/shell/</p>")


@app.get("/web/board")
@app.get("/web/board/")
def board_page():
    return FileResponse(web_root / "board" / "index.html")


@app.get("/web/admin")
@app.get("/web/admin/")
def admin_page():
    return FileResponse(web_root / "admin" / "index.html")


@app.get("/web/shell")
@app.get("/web/shell/")
def shell_page():
    return FileResponse(web_root / "shell" / "index.html")


if web_root.exists():
    app.mount("/web", StaticFiles(directory=str(web_root)), name="web")


def run():
    import uvicorn

    from app.paths import shop_listen_port

    uvicorn.run("app.main:app", host="127.0.0.1", port=shop_listen_port(), reload=False)


if __name__ == "__main__":
    run()
