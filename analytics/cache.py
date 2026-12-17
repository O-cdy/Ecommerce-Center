"""Short-TTL in-process overview cache; invalidate on collect / FX / site changes."""
from __future__ import annotations

import time
from typing import Any

_TTL_SEC = 30.0
_store: dict[str, tuple[float, dict[str, Any]]] = {}


def cache_get(key: str) -> dict[str, Any] | None:
    row = _store.get(key)
    if not row:
        return None
    ts, payload = row
    if time.monotonic() - ts > _TTL_SEC:
        _store.pop(key, None)
        return None
    return payload


def cache_set(key: str, payload: dict[str, Any]) -> None:
    _store[key] = (time.monotonic(), payload)


def invalidate(project_id: str | None = None) -> None:
    if project_id is None:
        _store.clear()
        return
    prefix = f"{project_id}|"
    for k in list(_store):
        if k.startswith(prefix):
            _store.pop(k, None)
