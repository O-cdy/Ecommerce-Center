from __future__ import annotations

import time
from pathlib import Path
from typing import Iterator

from collectors.price.http import (
    RateLimited,
    fetch_json,
    page_url,
    products_json_urls,
)
from collectors.price.normalize import product_facts_from_json_page, utc_now
from collectors.price.rawio import write_json_gz
from models import CollectJob, CollectSummary, Collector, PageBatch


class PriceCollector(Collector):
    data_type = "price"

    def __init__(self, *, page_delay: float = 0.35, max_pages: int = 500):
        self.page_delay = page_delay
        self.max_pages = max_pages

    def iter_pages(self, job: CollectJob) -> Iterator[PageBatch]:
        """Stream products.json pages; write each page as .json.gz; yield facts."""
        endpoints = products_json_urls(job.base_url)
        active = None
        last_error = None
        for ep in endpoints:
            try:
                probe = fetch_json(page_url(ep, 1))
                if isinstance(probe, dict) and "products" in probe:
                    active = ep
                    break
            except Exception as e:
                last_error = e
                continue
        if not active:
            yield PageBatch(page=1, facts=[], error_message=f"no products.json endpoint: {last_error}")
            return

        for page in range(1, self.max_pages + 1):
            url = page_url(active, page)
            try:
                payload = fetch_json(url)
            except RateLimited as e:
                yield PageBatch(page=page, facts=[], error_message=str(e))
                return
            except Exception as e:
                yield PageBatch(page=page, facts=[], error_message=str(e))
                return

            products = payload.get("products") if isinstance(payload, dict) else None
            if not products:
                break

            raw_path = Path(job.raw_dir) / f"{job.site_id}_p{page}.json.gz"
            write_json_gz(raw_path, payload)
            facts = product_facts_from_json_page(
                base_url=job.base_url,
                products=products,
                raw_payload_path=str(raw_path),
                currency_hint=job.currency_hint,
                captured_at=utc_now(),
            )
            yield PageBatch(page=page, facts=facts, raw_payload_path=str(raw_path))
            if self.page_delay:
                time.sleep(self.page_delay)

    def run_summary(self, job: CollectJob) -> CollectSummary:
        ok = fail = 0
        err = None
        for batch in self.iter_pages(job):
            if batch.error_message:
                fail += 1
                err = batch.error_message
            else:
                ok += 1
        return CollectSummary(pages_ok=ok, pages_failed=fail, error_message=err)
