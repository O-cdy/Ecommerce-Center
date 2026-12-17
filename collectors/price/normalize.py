from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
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

# ISO currencies that typically have 0 minor units in Shopify storefront JSON.
ZERO_DECIMAL_CURRENCIES = {
    "JPY",
    "KRW",
    "VND",
    "CLP",
    "ISK",
    "UGX",
    "XAF",
    "XOF",
    "XPF",
}

# Decimal currencies require an explicit fractional part (Shopify storefront style "899.00").
_DECIMAL_PRICE_RE = re.compile(r"^\d+\.\d{1,2}$")
_ZERO_DECIMAL_PRICE_RE = re.compile(r"^\d+(\.0+)?$")
_CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_currency_code(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().upper()
    if not _CURRENCY_RE.match(text):
        return None
    return text


def is_zero_decimal_currency(currency: str | None) -> bool:
    code = normalize_currency_code(currency)
    return bool(code and code in ZERO_DECIMAL_CURRENCIES)


def validate_shopify_price_string(raw: Any, currency: str | None) -> tuple[bool, str | None]:
    """Validate products.json price string against currency formatting rules."""
    if raw is None or raw == "":
        return False, "empty price"
    text = str(raw).strip()
    code = normalize_currency_code(currency)
    if not code:
        return False, "currency required for price format check"
    try:
        dec = Decimal(text)
    except (InvalidOperation, ValueError):
        return False, f"non-numeric price: {text}"
    if dec < 0:
        return False, f"negative price: {text}"
    if is_zero_decimal_currency(code):
        if not _ZERO_DECIMAL_PRICE_RE.match(text):
            return False, f"zero-decimal currency {code} expects integer/.00 string, got {text}"
    else:
        if not _DECIMAL_PRICE_RE.match(text):
            return False, f"decimal currency {code} expects standard decimal string, got {text}"
    return True, None


def price_from_js(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None


def price_from_json(value: Any) -> int | None:
    """Shopify products.json price → integer minor units via Decimal(str)*100."""
    if value is None or value == "":
        return None
    try:
        return int(Decimal(str(value)) * 100)
    except (InvalidOperation, ValueError):
        return None


def infer_currency(base_url: str, hint: str | None = None) -> str:
    """Prefer explicit hint; never invent silently for probe hard-gate (probe uses meta.json)."""
    code = normalize_currency_code(hint)
    if code:
        return code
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
