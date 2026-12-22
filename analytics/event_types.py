from __future__ import annotations

EVENT_ALIASES = {
    "new": "new",
    "新品": "new",
    "first_seen": "first_seen",
    "首次入库": "first_seen",
    "delisted": "delisted",
    "下架": "delisted",
    "restocked": "restocked",
    "恢复可售": "restocked",
    "price_down": "price_down",
    "降价": "price_down",
    "price_up": "price_up",
    "涨价": "price_up",
    "changed": "changed",
    "变更": "changed",
}

BASELINE_EVENT_CODES = ("new", "first_seen", "changed")
BASELINE_EVENT_RAW = tuple(
    raw for raw, code in EVENT_ALIASES.items() if code in BASELINE_EVENT_CODES
)


def event_code(value: str | None) -> str:
    raw = str(value or "").strip()
    return EVENT_ALIASES.get(raw, raw)
