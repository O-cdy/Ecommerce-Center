"""Authoritative variant label from option_values (board SSOT)."""
from __future__ import annotations

import json
from typing import Any


_DEFAULT_TITLE = "default title"


def _parse_options(raw: Any) -> dict[str, Any] | list[Any] | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return None
        if s.startswith("{") or s.startswith("["):
            try:
                parsed = json.loads(s)
            except Exception:
                return None
            if isinstance(parsed, (dict, list)):
                return parsed
        return None
    return None


def _is_noise(val: Any) -> bool:
    if val is None:
        return True
    s = str(val).strip()
    if not s:
        return True
    return s.casefold() == _DEFAULT_TITLE


def _ordered_values(obj: dict[str, Any] | list[Any]) -> list[str]:
    if isinstance(obj, list):
        return [str(v).strip() for v in obj if not _is_noise(v)]
    # Prefer option1..option3 then remaining keys in sorted order.
    out: list[str] = []
    used: set[str] = set()
    for key in ("option1", "option2", "option3"):
        if key in obj and not _is_noise(obj.get(key)):
            out.append(str(obj[key]).strip())
            used.add(key)
    for key in sorted(k for k in obj.keys() if k not in used):
        if not _is_noise(obj.get(key)):
            out.append(str(obj[key]).strip())
    return out


def build_variant_label(option_values: Any, product_title: str | None = None) -> str:
    """
    Join non-empty option values with ' / '.
    Return '' when empty, noise-only, or equal to product_title (case/space-insensitive).
    """
    parsed = _parse_options(option_values)
    if parsed is None:
        return ""
    parts = _ordered_values(parsed)
    label = " / ".join(parts).strip()
    if not label:
        return ""
    title = (product_title or "").strip()
    if title and label.casefold() == title.casefold():
        return ""
    return label
