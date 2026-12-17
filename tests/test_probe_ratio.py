from __future__ import annotations

from collectors.price.http import FetchError, RateLimited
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


def test_probe_fail_ratio_near_one_is_not_pass():
    """C7: ratio≈1 must NOT be rewritten to pass/100."""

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
    assert r.ratio is not None and abs(r.ratio - 1.0) < 0.01


def test_probe_fail_html_js():
    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "x", "variants": [{"id": 1, "price": "10.00"}]}]}
        raise FetchError("expected JSON but got HTML")

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert not r.ratio_ok
    assert r.status == "fail"


def test_probe_pending_on_js_429(monkeypatch):
    monkeypatch.setattr("collectors.price.probe.time.sleep", lambda _s: None)

    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "x", "variants": [{"id": 1, "price": "10.00"}]}]}
        raise RateLimited(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.status == "pending"
    assert not r.ratio_ok


def test_probe_secondary_jsonld_on_js_404():
    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "river", "variants": [{"id": 1, "price": "999.00"}]}]}
        if url.endswith(".js"):
            raise FetchError("HTTP 404 for products/river.js")
        raise AssertionError(url)

    html = """
    <html><head>
      <meta property="og:price:amount" content="999.00" />
      <script type="application/ld+json">
      {"@type":"Product","offers":{"@type":"Offer","price":"999.00","priceCurrency":"EUR"}}
      </script>
    </head></html>
    """

    r = probe_shopify_ratio(
        "https://www.ankersolix.com/de",
        fetch_json_fn=fetch,
        fetch_html_fn=lambda _u: html,
    )
    assert r.status == "pass"
    assert r.ratio_ok
    assert r.collect_mode == "products.json"
    assert r.reason and "secondary cross-check" in r.reason
    assert ".js returned 404" in r.reason


def test_probe_secondary_fail_when_page_price_mismatch():
    def fetch(url: str):
        if "products.json" in url:
            return {"products": [{"handle": "river", "variants": [{"id": 1, "price": "999.00"}]}]}
        if url.endswith(".js"):
            raise FetchError("HTTP 404 for products/river.js")
        raise AssertionError(url)

    html = '<meta property="og:price:amount" content="12.00" />'

    r = probe_shopify_ratio(
        "https://www.ankersolix.com/de",
        fetch_json_fn=fetch,
        fetch_html_fn=lambda _u: html,
    )
    assert r.status == "fail"
    assert not r.ratio_ok
