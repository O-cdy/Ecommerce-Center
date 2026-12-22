from __future__ import annotations

from pathlib import Path

from collectors.price import stream as stream_mod
from collectors.price.http import RateLimited
from models import CollectJob


def test_429_stops_site_with_error(tmp_path, monkeypatch):
    def boom(url: str):
        raise RateLimited(url, "HTTP 429", retry_after_s=12, status=429)

    monkeypatch.setattr(stream_mod, "fetch_json", boom)
    # first endpoint selection also uses fetch_json — will fail immediately
    coll = stream_mod.PriceCollector(page_delay=0)
    job = CollectJob(
        job_id="j",
        project_id="p",
        site_id="s",
        base_url="https://www.example.com",
        mode="products.json",
        data_type="price",
        business_date="2026-12-17",
        raw_dir=tmp_path,
    )
    batches = list(coll.iter_pages(job))
    assert len(batches) == 1
    assert batches[0].error_message
    assert "429" in batches[0].error_message or "no products.json" in batches[0].error_message
