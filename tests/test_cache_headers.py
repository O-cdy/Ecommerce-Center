from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_ui_assets_send_no_cache():
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert root.headers.get("cache-control") == "no-cache"
        script = client.get("/web/shell/app.js")
        assert script.status_code == 200
        assert script.headers.get("cache-control") == "no-cache"
        admin = client.get("/web/admin/")
        assert admin.status_code == 200
        assert admin.headers.get("cache-control") == "no-cache"
        css = client.get("/web/shared/chrome.css")
        assert css.status_code == 200
        assert css.headers.get("cache-control") == "no-cache"
