from __future__ import annotations

from collectors.price.rate_limit import get_limiter
from collectors.price.stream import PriceCollector
from collectors.seo.stub import SeoStub
from models import Collector

_REGISTRY: dict[str, Collector] = {
    "price": PriceCollector(),
    "seo": SeoStub(),
}


def get_collector(data_type: str, profile: str | None = None) -> Collector:
    key = (data_type or "").strip().lower()
    if key not in _REGISTRY:
        raise KeyError(f"unknown collector type: {data_type}")
    coll = _REGISTRY[key]
    if key == "price" and profile and hasattr(coll, "apply_profile"):
        coll.apply_profile(profile)
        limiter = get_limiter(profile)
        if hasattr(coll, "limiter"):
            coll.limiter = limiter
    return coll


def registered_types() -> list[str]:
    return sorted(_REGISTRY.keys())
