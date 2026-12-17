from __future__ import annotations

from collectors.price.http import FetchError, RateLimited
from collectors.price.probe import METHOD_JS_100X, METHOD_PRODUCTS_JSON, probe_shopify_ratio


def _listing(price="899.00", handle="delta-2"):
    return {
        "products": [
            {
                "handle": handle,
                "variants": [{"id": 1, "price": price, "available": True}],
            }
        ]
    }


def test_probe_pass_js_json_100x():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "USD"}
        if "products.json" in url:
            return _listing()
        if url.endswith(".js"):
            return {"handle": "delta-2", "variants": [{"id": 1, "price": 89900, "available": True}]}
        raise AssertionError(url)

    r = probe_shopify_ratio("https://us.ecoflow.com", fetch_json_fn=fetch)
    assert r.status == "pass"
    assert r.probe_method == METHOD_JS_100X
    assert r.currency == "USD"
    assert r.ratio and abs(r.ratio - 100) < 1


def test_probe_meta_currency_hard_gate():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "EUR"}
        if "products.json" in url:
            return _listing("1299.00")
        raise RateLimited(url)

    r = probe_shopify_ratio("https://eu.example.com", fetch_json_fn=fetch)
    assert r.status == "pass"
    assert r.currency == "EUR"
    assert r.probe_method == METHOD_PRODUCTS_JSON


def test_probe_missing_currency_pending():
    def fetch(url: str):
        if "meta.json" in url:
            raise FetchError("HTTP 404 meta")
        if "products.json" in url:
            return _listing()
        raise AssertionError(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.status == "pending"
    assert not r.ratio_ok or r.status == "pending"
    assert "currency" in (r.reason or "")


def test_probe_currency_hint_skips_meta():
    def fetch(url: str):
        if "meta.json" in url:
            raise AssertionError("should not fetch meta when hint provided")
        if "products.json" in url:
            return _listing()
        raise RateLimited(url)

    r = probe_shopify_ratio("https://example.com", currency_hint="USD", fetch_json_fn=fetch)
    assert r.status == "pass"
    assert r.currency == "USD"
    assert r.probe_method == METHOD_PRODUCTS_JSON


def test_probe_jpy_zero_decimal_format():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "JPY"}
        if "products.json" in url:
            return _listing("12800")
        raise RateLimited(url)

    r = probe_shopify_ratio("https://jp.example.com", fetch_json_fn=fetch)
    assert r.status == "pass"
    assert r.currency == "JPY"


def test_probe_bad_decimal_format_pending():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "USD"}
        if "products.json" in url:
            return _listing("899")  # missing .xx for decimal currency → pending
        raise AssertionError(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.status == "pending"
    assert "price format" in (r.reason or "")


def test_probe_js_200_contradiction_hard_fail():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "USD"}
        if "products.json" in url:
            return _listing("10.00")
        if url.endswith(".js"):
            return {"handle": "x", "variants": [{"id": 1, "price": 10}]}  # ratio≈1
        raise AssertionError(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.status == "fail"
    assert "contradiction" in (r.reason or "")


def test_probe_js_429_products_json_verified(monkeypatch):
    monkeypatch.setattr("collectors.price.probe.time.sleep", lambda _s: None)

    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "USD"}
        if "products.json" in url:
            return _listing()
        raise RateLimited(url)

    r = probe_shopify_ratio("https://example.com", fetch_json_fn=fetch)
    assert r.status == "pass"
    assert r.probe_method == METHOD_PRODUCTS_JSON
    assert "no forged 100x" in (r.reason or "")


def test_probe_js_404_products_json_verified():
    def fetch(url: str):
        if "meta.json" in url:
            return {"currency": "USD"}
        if "products.json" in url:
            return _listing()
        if url.endswith(".js"):
            raise FetchError("HTTP 404 for products/delta-2.js")
        raise AssertionError(url)

    r = probe_shopify_ratio(
        "https://example.com",
        fetch_json_fn=fetch,
        fetch_html_fn=lambda _u: '<meta property="og:price:amount" content="899.00" />',
    )
    assert r.status == "pass"
    assert r.probe_method == METHOD_PRODUCTS_JSON
