from __future__ import annotations

import gzip
import json
import time
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

DEFAULT_HEADERS = {
    # Browser-like UA (legacy lesson): some storefronts 429 bot-looking agents on /products/*.js
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/javascript,*/*;q=0.9",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
}


def _maybe_decompress(raw: bytes) -> bytes:
    if len(raw) >= 2 and raw[0] == 0x1F and raw[1] == 0x8B:
        return gzip.decompress(raw)
    # deflate / raw deflate heuristics
    if len(raw) >= 1 and raw[0] in (0x78,):
        try:
            return zlib.decompress(raw)
        except zlib.error:
            pass
    return raw


class RateLimited(Exception):
    def __init__(
        self,
        url: str,
        message: str = "HTTP 429",
        *,
        retry_after_s: float | None = None,
        status: int = 429,
    ):
        super().__init__(message)
        self.url = url
        self.retry_after_s = retry_after_s
        self.status = status


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        seconds = float(raw)
        if seconds < 0:
            return None
        return seconds
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        delta = (when - current).total_seconds()
        if delta < 0:
            return 0.0
        return delta
    except Exception:
        return None


class FetchError(Exception):
    pass


def join_base(base_url: str, path: str) -> str:
    """Join path onto base_url while preserving path prefix."""
    base = base_url.rstrip("/") + "/"
    rel = path.lstrip("/")
    return urljoin(base, rel)


def fetch_bytes(
    url: str,
    *,
    timeout: float = 30.0,
    headers: dict[str, str] | None = None,
    max_retries_5xx: int = 3,
) -> tuple[int, bytes, str]:
    hdrs = dict(DEFAULT_HEADERS)
    if headers:
        hdrs.update(headers)
    last_err: Exception | None = None
    for attempt in range(max_retries_5xx + 1):
        req = Request(url, headers=hdrs, method="GET")
        try:
            with urlopen(req, timeout=timeout) as resp:
                raw = _maybe_decompress(resp.read())
                ctype = resp.headers.get("Content-Type", "")
                return resp.status, raw, ctype
        except HTTPError as e:
            if e.code == 429:
                retry_after = None
                try:
                    retry_after = parse_retry_after(e.headers.get("Retry-After") if e.headers else None)
                except Exception:
                    retry_after = None
                raise RateLimited(
                    url,
                    "HTTP 429",
                    retry_after_s=retry_after,
                    status=429,
                ) from e
            if 500 <= e.code < 600 and attempt < max_retries_5xx:
                time.sleep(min(2 ** attempt, 8))
                last_err = e
                continue
            body = _maybe_decompress(e.read() if hasattr(e, "read") else b"")
            raise FetchError(f"HTTP {e.code} for {url}: {body[:200]!r}") from e
        except URLError as e:
            if attempt < max_retries_5xx:
                time.sleep(min(2 ** attempt, 8))
                last_err = e
                continue
            raise FetchError(f"network error for {url}: {e}") from e
    raise FetchError(f"exhausted retries for {url}: {last_err}")


def fetch_json(url: str, **kwargs: Any) -> Any:
    status, raw, ctype = fetch_bytes(url, **kwargs)
    text = raw.decode("utf-8", errors="replace").lstrip()
    if text.startswith("<!") or "html" in (ctype or "").lower():
        raise FetchError(f"expected JSON but got HTML from {url}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise FetchError(f"invalid JSON from {url}: {e}") from e


def products_json_urls(base_url: str) -> list[str]:
    """Primary + collections/all fallback endpoints (legacy Jackery lesson)."""
    primary = join_base(base_url, "/products.json?limit=250")
    fallback = join_base(base_url, "/collections/all/products.json?limit=250")
    return [primary, fallback]


def page_url(endpoint: str, page: int) -> str:
    if "page=" in endpoint:
        return endpoint
    sep = "&" if "?" in endpoint else "?"
    return f"{endpoint}{sep}page={page}"
