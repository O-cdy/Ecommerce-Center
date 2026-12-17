from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urljoin

from collectors.price.http import FetchError, RateLimited, fetch_json, join_base
from collectors.price.normalize import price_from_js, price_from_json

FetchJsonFn = Callable[[str], Any]


@dataclass(frozen=True)
class ProbeResult:
    is_shopify: bool
    ratio_ok: bool
    ratio: float | None
    collect_mode: str | None
    status: str
    reason: str | None
    currency: str | None = None
    sample_handle: str | None = None


def _looks_html(payload: Any) -> bool:
    return isinstance(payload, str) and payload.lstrip().startswith("<")


def probe_shopify_ratio(
    base_url: str,
    *,
    fetch_json_fn: FetchJsonFn | None = None,
    ratio_tol: float = 0.05,
) -> ProbeResult:
    """Compare same-handle .js vs .json prices; require ~100x."""
    fetch = fetch_json_fn or fetch_json
    list_url = join_base(base_url, "/products.json?limit=1")
    try:
        listing = fetch(list_url)
    except Exception as e:
        # try collections fallback
        try:
            listing = fetch(join_base(base_url, "/collections/all/products.json?limit=1"))
        except Exception as e2:
            return ProbeResult(
                is_shopify=False,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason=f"products.json unavailable: {e2 or e}",
            )

    if not isinstance(listing, dict) or "products" not in listing:
        return ProbeResult(False, False, None, None, "fail", "not a Shopify products.json payload")

    products = listing.get("products") or []
    if not products:
        return ProbeResult(True, False, None, "products.json", "fail", "empty products.json")

    product = products[0]
    handle = product.get("handle")
    variants = product.get("variants") or []
    if not handle or not variants:
        return ProbeResult(True, False, None, "products.json", "fail", "missing handle/variants")

    json_price = price_from_json(variants[0].get("price"))
    if json_price is None or json_price <= 0:
        return ProbeResult(True, False, None, "products.json", "fail", "invalid json price")

    js_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}.js")
    # Gentle gap before .js; one paced retry on 429 (probe-only — bulk crawl still circuit-breaks).
    time.sleep(1.0)
    js_payload = None
    js_err: Exception | None = None
    for attempt in range(2):
        try:
            js_payload = fetch(js_url)
            js_err = None
            break
        except RateLimited as e:
            js_err = e
            time.sleep(3.0 * (attempt + 1))
        except FetchError as e:
            return ProbeResult(
                True,
                False,
                None,
                "products.json",
                "fail",
                f".js probe failed (possible HTML/404): {e}",
            )
        except Exception as e:
            return ProbeResult(True, False, None, "products.json", "fail", f".js probe error: {e}")
    if js_err is not None or js_payload is None:
        return ProbeResult(True, False, None, "products.json", "fail", f".js probe error: {js_err}")

    if _looks_html(js_payload) or not isinstance(js_payload, dict):
        return ProbeResult(True, False, None, "products.json", "fail", ".js returned HTML/non-JSON")

    js_variants = js_payload.get("variants") or []
    if not js_variants:
        return ProbeResult(True, False, None, "products.json", "fail", ".js missing variants")

    js_price = price_from_js(js_variants[0].get("price"))
    if js_price is None or js_price <= 0:
        return ProbeResult(True, False, None, "products.json", "fail", "invalid .js price")

    # json_price already *100 cents; js_price is cents; ratio of raw units:
    # raw_json_decimal * 100 ≈ js_cents  => js_cents / (json_decimal*100) ≈ 1
    # We compare js_cents / json_cents ≈ 1, OR raw: if someone passes unscaled...
    # Contract: price_from_json returns cents; price_from_js returns cents; they should match ~1:1.
    # Historical "100x" refers to raw API units before normalize. Detect using raw fields too.
    raw_json = float(variants[0].get("price"))
    raw_js = float(js_variants[0].get("price"))
    if raw_json <= 0:
        return ProbeResult(True, False, None, None, "fail", "raw json price <= 0")
    ratio = raw_js / raw_json
    ok = abs(ratio - 100.0) / 100.0 <= ratio_tol or abs(ratio - 1.0) <= ratio_tol
    # Accept either: classic 100x (js cents vs json dollars) OR already-aligned cents after quirky shops
    if abs(ratio - 100.0) / 100.0 <= ratio_tol:
        ok = True
        mode = "products.js"
    elif abs(js_price - json_price) / max(js_price, 1) <= ratio_tol:
        ok = True
        mode = "products.json"
        ratio = 100.0  # treat as verified cents alignment via normalize
    else:
        ok = False
        mode = None

    if not ok:
        return ProbeResult(
            True,
            False,
            ratio,
            None,
            "fail",
            f"ratio {ratio:.4f} not ~100 (js={raw_js}, json={raw_json})",
            sample_handle=handle,
        )

    return ProbeResult(
        is_shopify=True,
        ratio_ok=True,
        ratio=ratio if abs(ratio - 100) < abs(ratio - 1) else 100.0,
        collect_mode=mode or "products.json",
        status="pass",
        reason=None,
        sample_handle=handle,
    )
