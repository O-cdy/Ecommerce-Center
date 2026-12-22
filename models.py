from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator


@dataclass(frozen=True)
class CollectJob:
    job_id: str
    project_id: str
    site_id: str
    base_url: str
    mode: str
    data_type: str
    business_date: str
    raw_dir: Path
    currency_hint: str | None = None


@dataclass(frozen=True)
class VariantPriceFact:
    handle: str
    title: str
    vendor: str | None
    product_type: str | None
    tags: list[str] | None
    featured_image: str | None
    variant_id: str | int
    sku: str | None
    option_values: dict[str, Any] | None
    price: int
    compare_at_price: int | None
    available: bool
    currency: str
    source_url: str
    captured_at: str
    raw_payload_path: str


@dataclass
class PageBatch:
    page: int
    facts: list[VariantPriceFact] = field(default_factory=list)
    raw_payload_path: str | None = None
    error_message: str | None = None
    http_status: int | None = None
    retry_after_s: float | None = None


@dataclass
class CollectSummary:
    pages_ok: int = 0
    pages_failed: int = 0
    error_message: str | None = None


class Collector:
    data_type: str

    def iter_pages(self, job: CollectJob) -> Iterator[PageBatch]:
        raise NotImplementedError
