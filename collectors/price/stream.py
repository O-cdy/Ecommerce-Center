from __future__ import annotations

from pathlib import Path
from typing import Iterator

from collectors.price.http import (
    RateLimited,
    fetch_json,
    page_url,
    products_json_urls,
)
from collectors.price.normalize import product_facts_from_json_page, utc_now
from collectors.price.rate_limit import RateLimiter, get_profile, host_from_url
from collectors.price.rawio import write_json_gz
from models import CollectJob, CollectSummary, Collector, PageBatch


class PriceCollector(Collector):
    data_type = "price"

    def __init__(
        self,
        *,
        page_delay: float | None = None,
        max_pages: int = 500,
        limiter: RateLimiter | None = None,
        profile: str | None = None,
    ):
        self.page_delay = page_delay
        self.max_pages = max_pages
        self.limiter = limiter
        self.profile_name = profile

    def apply_profile(self, profile: str | None) -> None:
        spec = get_profile(profile)
        self.profile_name = spec.name
        self.page_delay = spec.min_page_interval
        if self.limiter is None:
            self.limiter = RateLimiter(spec)
        else:
            self.limiter.apply_profile(spec)

    def _pace(self, host: str) -> None:
        if self.limiter is not None:
            self.limiter.acquire(host)
            return
        delay = self.page_delay or 0
        if delay:
            import time

            time.sleep(delay)

    def _emit_page(self, job: CollectJob, page: int, payload: dict) -> PageBatch | None:
        products = payload.get("products") if isinstance(payload, dict) else None
        if not products:
            return None
        raw_path = Path(job.raw_dir) / f"{job.site_id}_p{page}.json.gz"
        write_json_gz(raw_path, payload)
        facts = product_facts_from_json_page(
            base_url=job.base_url,
            products=products,
            raw_payload_path=str(raw_path),
            currency_hint=job.currency_hint,
            captured_at=utc_now(),
        )
        return PageBatch(page=page, facts=facts, raw_payload_path=str(raw_path))

    def iter_pages(self, job: CollectJob) -> Iterator[PageBatch]:
        """Stream products.json pages; write each page as .json.gz; yield facts."""
        host = host_from_url(job.base_url)
        endpoints = products_json_urls(job.base_url)
        active = None
        first_payload = None
        last_error = None
        for ep in endpoints:
            try:
                self._pace(host)
                probe = fetch_json(page_url(ep, 1))
                if isinstance(probe, dict) and "products" in probe:
                    active = ep
                    first_payload = probe
                    break
            except RateLimited as e:
                yield PageBatch(
                    page=1,
                    facts=[],
                    error_message=str(e),
                    http_status=429,
                    retry_after_s=e.retry_after_s,
                )
                return
            except Exception as e:
                last_error = e
                continue
        if not active or first_payload is None:
            yield PageBatch(page=1, facts=[], error_message=f"no products.json endpoint: {last_error}")
            return

        for page in range(1, self.max_pages + 1):
            if page == 1:
                payload = first_payload
            else:
                url = page_url(active, page)
                try:
                    self._pace(host)
                    payload = fetch_json(url)
                except RateLimited as e:
                    yield PageBatch(
                        page=page,
                        facts=[],
                        error_message=str(e),
                        http_status=429,
                        retry_after_s=e.retry_after_s,
                    )
                    return
                except Exception as e:
                    yield PageBatch(page=page, facts=[], error_message=str(e))
                    return

            batch = self._emit_page(job, page, payload if isinstance(payload, dict) else {})
            if batch is None:
                break
            yield batch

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
