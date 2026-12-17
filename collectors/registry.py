from __future__ import annotations

from collectors.price.stream import PriceCollector
from collectors.seo.stub import SeoStub
from models import Collector

_REGISTRY: dict[str, Collector] = {
    "price": PriceCollector(),
    "seo": SeoStub(),
}


def get_collector(data_type: str) -> Collector:
    key = (data_type or "").strip().lower()
    if key not in _REGISTRY:
        raise KeyError(f"unknown collector type: {data_type}")
    return _REGISTRY[key]


def registered_types() -> list[str]:
    return sorted(_REGISTRY.keys())
