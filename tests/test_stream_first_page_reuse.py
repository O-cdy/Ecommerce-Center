from __future__ import annotations

from pathlib import Path

from collectors.price import stream as stream_mod
from models import CollectJob


def test_stream_reuses_first_page_payload(tmp_path: Path, monkeypatch):
    calls: list[str] = []
    pages = {
        1: {"products": [{"handle": "a", "title": "A", "variants": [{"id": 1, "price": "10.00", "available": True}]}]},
        2: {"products": [{"handle": "b", "title": "B", "variants": [{"id": 2, "price": "20.00", "available": True}]}]},
        3: {"products": []},
    }

    def fake_fetch(url: str):
        calls.append(url)
        if "page=2" in url:
            return pages[2]
        if "page=3" in url:
            return pages[3]
        return pages[1]

    monkeypatch.setattr(stream_mod, "fetch_json", fake_fetch)
    coll = stream_mod.PriceCollector(page_delay=0)
    job = CollectJob(
        job_id="j1",
        project_id="p1",
        site_id="s1",
        base_url="https://www.example.com",
        mode="products.json",
        data_type="price",
        business_date="2026-12-19",
        raw_dir=tmp_path,
        currency_hint="USD",
    )
    batches = list(coll.iter_pages(job))
    page1 = [u for u in calls if "page=1" in u or ("page=" not in u)]
    # page_url always appends page=N
    page1 = [u for u in calls if "page=1" in u]
    assert len(page1) == 1
    assert len(batches) == 2
    assert batches[0].facts[0].handle == "a"
    assert batches[1].facts[0].handle == "b"
