from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


@dataclass(frozen=True)
class CollectProfile:
    name: str
    min_page_interval: float
    global_rate: float
    host_rate: float
    max_site_retries: int
    retry_after_cap: float
    default_retry_after: float
    cross_host_429_threshold: int
    global_cooldown_s: float
    label: str
    description: str
    label_en: str
    description_en: str


PROFILES: dict[str, CollectProfile] = {
    "conservative": CollectProfile(
        name="conservative",
        min_page_interval=1.2,
        global_rate=0.6,
        host_rate=0.4,
        max_site_retries=2,
        retry_after_cap=120.0,
        default_retry_after=30.0,
        cross_host_429_threshold=2,
        global_cooldown_s=60.0,
        label="保守",
        description="页间隔下限 1.2s；全局限速更低；429 最多补采 2 次；Retry-After 上限 120s。",
        label_en="Conservative",
        description_en="Minimum page interval 1.2s; lower global rate; at most 2 retries after 429; Retry-After cap 120s.",
    ),
    "balanced": CollectProfile(
        name="balanced",
        min_page_interval=0.5,
        global_rate=1.2,
        host_rate=0.8,
        max_site_retries=2,
        retry_after_cap=60.0,
        default_retry_after=15.0,
        cross_host_429_threshold=3,
        global_cooldown_s=30.0,
        label="平衡",
        description="默认档。页间隔下限 0.5s；全局限速中等；429 最多补采 2 次；Retry-After 上限 60s。",
        label_en="Balanced",
        description_en="Default profile. Minimum page interval 0.5s; medium global rate; at most 2 retries after 429; Retry-After cap 60s.",
    ),
    "smoke": CollectProfile(
        name="smoke",
        min_page_interval=0.2,
        global_rate=4.0,
        host_rate=2.5,
        max_site_retries=1,
        retry_after_cap=15.0,
        default_retry_after=5.0,
        cross_host_429_threshold=5,
        global_cooldown_s=10.0,
        label="冒烟",
        description="仅用于本机冒烟。页间隔下限 0.2s；全局限速较高；429 最多补采 1 次；Retry-After 上限 15s。",
        label_en="Smoke",
        description_en="For local smoke only. Minimum page interval 0.2s; higher global rate; at most 1 retry after 429; Retry-After cap 15s.",
    ),
}

DEFAULT_PROFILE = "balanced"


def get_profile(name: str | None) -> CollectProfile:
    key = (name or DEFAULT_PROFILE).strip().lower()
    if key not in PROFILES:
        raise ValueError(f"unknown collect profile: {name}")
    return PROFILES[key]


def profile_catalog() -> list[dict[str, Any]]:
    return [
        {
            "id": p.name,
            "label": p.label,
            "description": p.description,
            "label_zh": p.label,
            "label_en": p.label_en,
            "description_zh": p.description,
            "description_en": p.description_en,
            "min_page_interval": p.min_page_interval,
            "max_site_retries": p.max_site_retries,
            "retry_after_cap": p.retry_after_cap,
        }
        for p in PROFILES.values()
    ]


def host_from_url(url: str | None) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = urlparse(raw).hostname or ""
    except Exception:
        host = ""
    return host.lower()


class TokenBucket:
    def __init__(self, rate: float, burst: float = 1.0):
        self.rate = max(float(rate), 0.01)
        self.burst = max(float(burst), 1.0)
        self.tokens = self.burst
        self.updated = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            wait = 0.0
            with self._lock:
                now = time.monotonic()
                elapsed = max(0.0, now - self.updated)
                self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
                self.updated = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                wait = (1.0 - self.tokens) / self.rate
            time.sleep(max(wait, 0.001))


class RateLimiter:
    """Global + per-host token buckets, plus a hard page-interval floor."""

    def __init__(self, profile: CollectProfile | str | None = None):
        self.profile = profile if isinstance(profile, CollectProfile) else get_profile(profile)
        self._global = TokenBucket(self.profile.global_rate, burst=1.0)
        self._hosts: dict[str, TokenBucket] = {}
        self._last_host: dict[str, float] = {}
        self._lock = threading.Lock()

    def apply_profile(self, profile: CollectProfile | str | None) -> None:
        nxt = profile if isinstance(profile, CollectProfile) else get_profile(profile)
        if nxt.name == self.profile.name:
            return
        with self._lock:
            self.profile = nxt
            self._global = TokenBucket(nxt.global_rate, burst=1.0)
            self._hosts.clear()
            self._last_host.clear()

    def _host_bucket(self, host: str) -> TokenBucket:
        bucket = self._hosts.get(host)
        if bucket is None:
            bucket = TokenBucket(self.profile.host_rate, burst=1.0)
            self._hosts[host] = bucket
        return bucket

    def acquire(self, host: str | None) -> None:
        key = (host or "").strip().lower() or "_"
        self._global.acquire()
        with self._lock:
            bucket = self._host_bucket(key)
        bucket.acquire()
        floor = self.profile.min_page_interval
        if floor <= 0:
            return
        while True:
            wait = 0.0
            with self._lock:
                now = time.monotonic()
                last = self._last_host.get(key)
                if last is None or now - last >= floor:
                    self._last_host[key] = now
                    return
                wait = floor - (now - last)
            time.sleep(max(wait, 0.001))


_LIMITER: RateLimiter | None = None
_LIMITER_LOCK = threading.Lock()


def get_limiter(profile: str | None = None) -> RateLimiter:
    global _LIMITER
    with _LIMITER_LOCK:
        if _LIMITER is None:
            _LIMITER = RateLimiter(profile or DEFAULT_PROFILE)
        elif profile:
            _LIMITER.apply_profile(profile)
        return _LIMITER


def reset_limiter() -> None:
    global _LIMITER
    with _LIMITER_LOCK:
        _LIMITER = None
