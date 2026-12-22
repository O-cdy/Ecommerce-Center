"""Parse shop CHANGELOG.md into structured entries."""

from __future__ import annotations

import re
from pathlib import Path

from app.paths import ROOT

_HEAD = re.compile(r"^##\s+(.+)$")
_SECTION = re.compile(r"^###\s+(.+)$")


def parse_changelog(text: str) -> list[dict]:
    entries: list[dict] = []
    current: dict | None = None
    section: dict | None = None
    body: list[str] = []

    def flush() -> None:
        nonlocal body
        lines = [line.strip() for line in body if line.strip()]
        if current is None:
            body = []
            return
        if section is not None:
            section["paragraphs"].extend(lines)
        elif lines:
            if not current.get("title"):
                current["title"] = lines[0]
                current["body"].extend(lines[1:] or lines[:1])
            else:
                current["body"].extend(lines)
        body = []

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not line.startswith("##"):
            continue
        head = _HEAD.match(line)
        if head:
            flush()
            if current is not None:
                entries.append(current)
            heading = head.group(1).strip()
            current = {"version": heading, "date": heading, "title": "", "body": [], "sections": []}
            section = None
            continue
        if current is None:
            continue
        sec = _SECTION.match(line)
        if sec:
            flush()
            section = {"title": sec.group(1).strip(), "paragraphs": []}
            current["sections"].append(section)
            continue
        if line.startswith("- "):
            body.append(line[2:])
            continue
        body.append(line)
    flush()
    if current is not None:
        entries.append(current)
    cleaned = []
    for item in entries:
        if not item.get("title"):
            item["title"] = item.get("version") or ""
        if not item["body"]:
            item["body"] = [item["title"]]
        if not item["sections"]:
            item.pop("sections", None)
        cleaned.append(item)
    if not cleaned:
        raise ValueError("changelog is invalid")
    return cleaned


def load_changelog() -> list[dict]:
    path = ROOT / "CHANGELOG.md"
    if not path.is_file():
        raise ValueError("changelog is missing")
    return parse_changelog(path.read_text(encoding="utf-8"))
