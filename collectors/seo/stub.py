from __future__ import annotations

from typing import Iterator

from models import CollectJob, CollectSummary, Collector, PageBatch


class SeoStub(Collector):
    data_type = "seo"

    def iter_pages(self, job: CollectJob) -> Iterator[PageBatch]:
        # Intentionally empty: SEO registered but not executed in phase 1.
        yield from ()

    def run_summary(self, job: CollectJob) -> CollectSummary:
        return CollectSummary(pages_ok=0, pages_failed=0, error_message="未执行")
