from __future__ import annotations

from collectors.price.http import join_base
from collectors.price.normalize import (
    price_from_js,
    price_from_json,
    product_facts_from_js,
    product_facts_from_json_page,
)


def test_price_scaling():
    assert price_from_json("19.99") == 1999
    assert price_from_js(1999) == 1999
    assert price_from_json("12800") == 1280000  # JPY-style integer string *100


def test_path_prefix_join():
    assert join_base("https://www.anker.com/de", "/products.json") == "https://www.anker.com/de/products.json"


def test_json_page_facts_official_fields():
    products = [
        {
            "handle": "q1-pro",
            "title": "Q1 Pro",
            "vendor": "Keychron",
            "product_type": "Keyboard",
            "tags": ["mech"],
            "featured_image": "https://cdn.example/q1.jpg",
            "variants": [
                {"id": 1, "sku": "Q1", "price": "174.00", "compare_at_price": "194.00", "available": True},
            ],
        }
    ]
    facts = product_facts_from_json_page(
        base_url="https://www.keychron.com",
        products=products,
        raw_payload_path="data/raw/x.json.gz",
        currency_hint="USD",
    )
    assert len(facts) == 1
    f = facts[0]
    assert f.handle == "q1-pro"
    assert f.price == 17400
    assert f.compare_at_price == 19400
    assert f.featured_image.startswith("https://")
    assert f.currency == "USD"


def test_js_facts_keep_cent_integers():
    product = {
        "handle": "delta-2",
        "title": "DELTA 2",
        "type": "Portable",
        "vendor": "EcoFlow",
        "variants": [{"id": 9, "sku": "D2", "price": 89900, "compare_at_price": 99900, "available": True}],
    }
    facts = product_facts_from_js(
        base_url="https://us.ecoflow.com",
        product=product,
        raw_payload_path="data/raw/y.json.gz",
    )
    assert facts[0].price == 89900
    assert facts[0].product_type == "Portable"
