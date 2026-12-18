from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_collectors_forbid_sqlite_repository_analytics_fx():
    bad = []
    for p in (ROOT / "collectors").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bsqlite3\b|\brepository\b|\bRepository\b|\banalytics\b|\bfx\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_api_forbids_direct_http_clients():
    bad = []
    for p in (ROOT / "api").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bhttpx\b|\brequests\b|\burllib\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_fx_allows_urllib_but_not_business_price_writes():
    bad = []
    for p in (ROOT / "fx").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bapply_page_batch\b|\bapply_price_facts\b|\bvariant_latest\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_analytics_forbids_http_and_direct_sqlite_connect():
    bad = []
    for p in (ROOT / "analytics").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bhttpx\b|\brequests\b|\burllib\b|\bsqlite3\.connect\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_board_js_forbids_shell_admin_paths():
    """Board must not embed shell/admin modules; hop links with project_id are allowed."""
    board = ROOT / "web" / "board"
    if not board.exists():
        return
    bad = []
    for p in board.rglob("*.js"):
        text = p.read_text(encoding="utf-8")
        # Forbid relative module imports into shell/admin
        if re.search(r"\.\./shell|\.\./admin|from\s+['\"].*admin/", text):
            bad.append(str(p.relative_to(ROOT)))
            continue
        # Strip allowed Board↔Shell/Admin hop URLs (scheme B: admin via shell?view=admin)
        stripped = re.sub(r"""['"`]/web/shell/\?[^'"`]*['"`]""", "", text)
        stripped = re.sub(r"""['"`]/web/admin/\?[^'"`]*['"`]""", "", stripped)
        stripped = re.sub(r"""['"`]/web/admin/['"`]""", "", stripped)
        if re.search(r"/web/shell/|/web/admin/", stripped):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_storage_is_sole_sqlite_connect_writer_entry():
    # fx/analytics must not call sqlite3.connect
    for pkg in ("fx", "analytics"):
        bad = []
        d = ROOT / pkg
        if not d.exists():
            continue
        for p in d.rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            if "sqlite3.connect" in text:
                bad.append(str(p.relative_to(ROOT)))
        assert bad == [], bad
