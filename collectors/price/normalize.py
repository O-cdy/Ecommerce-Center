from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

from models import VariantPriceFact

MARKET_CURRENCY = {
    "us": "USD",
    "uk": "GBP",
    "gb": "GBP",
    "eu": "EUR",
    "de": "EUR",
    "fr": "EUR",
    "jp": "JPY",
    "ca": "CAD",
    "au": "AUD",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def price_from_js(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(round(float(value)))


def price_from_json(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(round(float(value) * 100))


def infer_currency(base_url: str, hint: str | None = None) -> str:
    if hint:
        return hint.upper()
    # path token
    from urllib.parse import urlparse

    p = urlparse(base_url)
    path = p.path.strip("/").split("/")
    if path and path[0].lower() in MARKET_CURRENCY:
        return MARKET_CURRENCY[path[0].lower()]
    host = p.netloc.lower().split(".")
    if host and host[0] in MARKET_CURRENCY:
        return MARKET_CURRENCY[host[0]]
    return "USD"


def featured_image_url(product: dict[str, Any]) -> str | None:
    img = product.get("featured_image")
    if isinstance(img, str) and img:
        return img
    if isinstance(img, dict):
        return img.get("src") or img.get("url")
    images = product.get("images") or []
    if images and isinstance(images[0], dict):
        return images[0].get("src")
    if images and isinstance(images[0], str):
        return images[0]
    return None


def product_facts_from_json_page(
    *,
    base_url: str,
    products: list[dict[str, Any]],
    raw_payload_path: str,
    currency_hint: str | None = None,
    captured_at: str | None = None,
) -> list[VariantPriceFact]:
    currency = infer_currency(base_url, currency_hint)
    captured = captured_at or utc_now()
    out: list[VariantPriceFact] = []
    for product in products:
        handle = product.get("handle") or ""
        if not handle:
            continue
        title = product.get("title") or handle
        vendor = product.get("vendor")
        product_type = product.get("product_type") or product.get("type")
        tags = product.get("tags")
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        image = featured_image_url(product)
        source_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}")
        for variant in product.get("variants") or []:
            price = price_from_json(variant.get("price"))
            if price is None:
                continue
            compare = price_from_json(variant.get("compare_at_price"))
            options = {}
            for i in range(1, 4):
                key = f"option{i}"
                if variant.get(key):
                    options[key] = variant[key]
            out.append(
                VariantPriceFact(
                    handle=handle,
                    title=title,
                    vendor=vendor,
                    product_type=product_type,
                    tags=tags if isinstance(tags, list) else None,
                    featured_image=image,
                    variant_id=variant.get("id") or variant.get("sku") or f"{handle}-{len(out)}",
                    sku=variant.get("sku"),
                    option_values=options or None,
                    price=price,
                    compare_at_price=compare,
                    available=bool(variant.get("available", True)),
                    currency=currency,
                    source_url=source_url,
                    captured_at=captured,
                    raw_payload_path=raw_payload_path,
                )
            )
    return out


def product_facts_from_js(
    *,
    base_url: str,
    product: dict[str, Any],
    raw_payload_path: str,
    currency_hint: str | None = None,
    captured_at: str | None = None,
) -> list[VariantPriceFact]:
    """Normalize /products/<handle>.js payload (cent integers)."""
    currency = infer_currency(base_url, currency_hint)
    captured = captured_at or utc_now()
    handle = product.get("handle") or ""
    title = product.get("title") or handle
    vendor = product.get("vendor")
    product_type = product.get("type") or product.get("product_type")
    tags = product.get("tags")
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    image = featured_image_url(product)
    source_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}")
    out: list[VariantPriceFact] = []
    for variant in product.get("variants") or []:
        price = price_from_js(variant.get("price"))
        if price is None:
            continue
        compare = price_from_js(variant.get("compare_at_price"))
        out.append(
            VariantPriceFact(
                handle=handle,
                title=title,
                vendor=vendor,
                product_type=product_type,
                tags=tags if isinstance(tags, list) else None,
                featured_image=image,
                variant_id=variant.get("id") or variant.get("sku") or f"{handle}-{len(out)}",
                sku=variant.get("sku"),
                option_values=None,
                price=price,
                compare_at_price=compare,
                available=bool(variant.get("available", True)),
                currency=currency,
                source_url=source_url,
                captured_at=captured,
                raw_payload_path=raw_payload_path,
            )
        )
    return out
