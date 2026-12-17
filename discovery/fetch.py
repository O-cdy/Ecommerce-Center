from __future__ import annotations

from collectors.price.http import fetch_bytes


def fetch_text(url: str, timeout: float = 20.0) -> str:
    _status, raw, _ctype = fetch_bytes(url, timeout=timeout)
    return raw.decode("utf-8", errors="replace")
