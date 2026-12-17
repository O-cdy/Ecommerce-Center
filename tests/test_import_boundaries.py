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
    """Board must not embed shell/admin modules; hop link with project_id is allowed."""
    board = ROOT / "web" / "board"
    if not board.exists():
        return
    bad = []
    for p in board.rglob("*.js"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"/web/shell/|\.\./shell|\.\./admin", text):
            bad.append(str(p.relative_to(ROOT)))
            continue
        # Strip allowed Board↔Admin hop URLs, then flag any remaining /web/admin/
        stripped = re.sub(r"""['"`]/web/admin/\?project_id=.*?['"`]""", "", text)
        stripped = re.sub(r"""['"`]/web/admin/['"`]""", "", stripped)
        if "/web/admin/" in stripped:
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
