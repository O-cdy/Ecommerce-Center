from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from api import board, fx, jobs, projects, sites
from app.paths import ROOT, ensure_data_dirs
from app.scheduler import scheduler
from app.worker import worker
from storage.db import connect, init_db
from storage.repository import Repository
from app.paths import get_db_path


def _load_display_name() -> str:
    manifest = ROOT / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return data.get("display_name") or "Ecommerce Center"
    except Exception:
        return "Ecommerce Center"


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
app.include_router(projects.router)
app.include_router(sites.router)
app.include_router(jobs.router)
app.include_router(board.router)
app.include_router(fx.router)

web_root = ROOT / "web"


@app.get("/api/health")
def health():
    return {"ok": True, "service": "shop-intel", "display_name": _load_display_name()}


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

    uvicorn.run("app.main:app", host="127.0.0.1", port=8767, reload=False)


if __name__ == "__main__":
    run()
