from __future__ import annotations

from collectors.price.probe import probe_shopify_ratio


def test_probe_pass_classic_100x():
    def fetch(url: str):
        if url.endswith("products.json?limit=1") or "products.json?limit=1" in url:
            return {
                "products": [
                    {
                        "handle": "delta-2",
                        "variants": [{"id": 1, "price": "899.00", "available": True}],
                    }
                ]
            }
        if url.endswith(".js"):
            return {"handle": "delta-2", "variants": [{"id": 1, "price": 89900, "available": True}]}
        raise AssertionError(url)

    r = probe_shopify_ratio("https://us.ecoflow.com", fetch_json_fn=fetch)
    assert r.is_shopify and r.ratio_ok and r.status == "pass"
    assert r.ratio and abs(r.ratio - 100) < 1


def test_probe_fail_bad_ratio():
    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "x", "variants": [{"id": 1, "price": "10.00"}]}]}
        if url.endswith(".js"):
            return {"handle": "x", "variants": [{"id": 1, "price": 10}]}
        raise AssertionError(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.is_shopify
    assert not r.ratio_ok
    assert r.status == "fail"


def test_probe_fail_html_js():
    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "x", "variants": [{"id": 1, "price": "10.00"}]}]}
        raise Exception("expected JSON but got HTML")

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert not r.ratio_ok
