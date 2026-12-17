from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_collectors_forbid_sqlite_and_repository():
    bad = []
    for p in (ROOT / "collectors").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bsqlite3\b|\brepository\b|\bRepository\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad


def test_api_forbids_direct_http_clients():
    bad = []
    for p in (ROOT / "api").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if re.search(r"\bhttpx\b|\brequests\b|\burllib\b", text):
            bad.append(str(p.relative_to(ROOT)))
    assert bad == [], bad
