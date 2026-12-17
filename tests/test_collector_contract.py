from __future__ import annotations

from pathlib import Path

from collectors.registry import get_collector, registered_types
from collectors.seo.stub import SeoStub
from models import CollectJob, PageBatch


def test_registry_has_price_and_seo():
    assert registered_types() == ["price", "seo"]
    assert get_collector("price").data_type == "price"
    assert get_collector("seo").data_type == "seo"


def test_seo_stub_yields_nothing(tmp_path: Path):
    job = CollectJob(
        job_id="j1",
        project_id="p1",
        site_id="s1",
        base_url="https://example.com",
        mode="products.json",
        data_type="seo",
        business_date="2026-12-17",
        raw_dir=tmp_path,
    )
    batches = list(SeoStub().iter_pages(job))
    assert batches == []
    summary = SeoStub().run_summary(job)
    assert summary.error_message == "未执行"


def test_price_collector_streams_pages(tmp_path: Path, monkeypatch):
    from collectors.price import stream as stream_mod

    pages = {
        1: {"products": [{"handle": "a", "title": "A", "variants": [{"id": 1, "price": "10.00", "available": True}]}]},
        2: {"products": [{"handle": "b", "title": "B", "variants": [{"id": 2, "price": "20.00", "available": True}]}]},
        3: {"products": []},
    }

    def fake_fetch(url: str):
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
        base_url="https://www.example.com/de",
        mode="products.json",
        data_type="price",
        business_date="2026-12-17",
        raw_dir=tmp_path,
        currency_hint="EUR",
    )
    batches = list(coll.iter_pages(job))
    assert len(batches) == 2
    assert all(isinstance(b, PageBatch) for b in batches)
    assert batches[0].raw_payload_path.endswith(".json.gz")
    assert Path(batches[0].raw_payload_path).exists()
    assert batches[0].facts[0].price == 1000
    assert batches[1].facts[0].handle == "b"
