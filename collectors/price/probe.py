from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urljoin

from collectors.price.http import FetchError, RateLimited, fetch_bytes, fetch_json, join_base
from collectors.price.normalize import price_from_js, price_from_json

FetchJsonFn = Callable[[str], Any]
FetchHtmlFn = Callable[[str], str]


@dataclass(frozen=True)
class ProbeResult:
    is_shopify: bool
    ratio_ok: bool
    ratio: float | None
    collect_mode: str | None
    status: str  # pass | fail | pending
    reason: str | None
    currency: str | None = None
    sample_handle: str | None = None


def _clean_reason(text: str | None, *, limit: int = 240) -> str | None:
    """Keep probe_reason UI-safe: strip HTML tags and collapse whitespace."""
    if text is None:
        return None
    stripped = re.sub(r"<[^>]+>", " ", str(text))
    stripped = re.sub(r"\s+", " ", stripped).strip()
    if len(stripped) > limit:
        stripped = stripped[: limit - 1] + "…"
    return stripped or None


def _result(
    *,
    is_shopify: bool,
    ratio_ok: bool,
    ratio: float | None,
    collect_mode: str | None,
    status: str,
    reason: str | None,
    currency: str | None = None,
    sample_handle: str | None = None,
) -> ProbeResult:
    return ProbeResult(
        is_shopify=is_shopify,
        ratio_ok=ratio_ok,
        ratio=ratio,
        collect_mode=collect_mode,
        status=status,
        reason=_clean_reason(reason),
        currency=currency,
        sample_handle=sample_handle,
    )


def _looks_html(payload: Any) -> bool:
    return isinstance(payload, str) and payload.lstrip().startswith("<")


def _is_404(err: Exception) -> bool:
    text = str(err)
    return "HTTP 404" in text or " 404 " in text or text.startswith("HTTP 404")


def _default_fetch_html(url: str) -> str:
    _status, raw, _ctype = fetch_bytes(
        url,
        headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
    )
    return raw.decode("utf-8", errors="replace")


def _extract_page_prices(html: str) -> list[float]:
    """Pull decimal prices from JSON-LD Product offers and og:price:amount."""
    found: list[float] = []
    for m in re.finditer(
        r'<meta[^>]+(?:property|name)=["\']og:price:amount["\'][^>]*>',
        html,
        flags=re.I,
    ):
        tag = m.group(0)
        cm = re.search(r'content=["\']([^"\']+)["\']', tag, flags=re.I)
        if cm:
            try:
                found.append(float(cm.group(1).replace(",", "")))
            except ValueError:
                pass
    for m in re.finditer(
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:price:amount["\'][^>]*>',
        html,
        flags=re.I,
    ):
        try:
            found.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass

    for block in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        flags=re.I | re.S,
    ):
        raw = block.group(1).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        found.extend(_prices_from_ld(data))
    return found


def _prices_from_ld(node: Any) -> list[float]:
    out: list[float] = []
    if isinstance(node, list):
        for item in node:
            out.extend(_prices_from_ld(item))
        return out
    if not isinstance(node, dict):
        return out
    types = node.get("@type")
    type_list = types if isinstance(types, list) else [types]
    type_names = {str(t).lower() for t in type_list if t}
    if "product" in type_names or "productgroup" in type_names:
        offers = node.get("offers")
        out.extend(_prices_from_offers(offers))
    for key in ("@graph", "mainEntity", "itemListElement"):
        if key in node:
            out.extend(_prices_from_ld(node[key]))
    return out


def _prices_from_offers(offers: Any) -> list[float]:
    out: list[float] = []
    if offers is None:
        return out
    if isinstance(offers, list):
        for o in offers:
            out.extend(_prices_from_offers(o))
        return out
    if isinstance(offers, dict):
        price = offers.get("price")
        if price is not None and price != "":
            try:
                out.append(float(str(price).replace(",", "")))
            except ValueError:
                pass
        if "offers" in offers:
            out.extend(_prices_from_offers(offers["offers"]))
    return out


def _prices_aligned(a: float, b: float, *, tol: float = 0.05) -> bool:
    if a <= 0 or b <= 0:
        return False
    return abs(a - b) / max(a, b) <= tol


def probe_secondary_jsonld(
    base_url: str,
    *,
    handle: str,
    json_decimal_price: float,
    fetch_html_fn: FetchHtmlFn | None = None,
    ratio_tol: float = 0.05,
) -> ProbeResult:
    """Second cross-check when /products/<handle>.js is explicitly 404.

    Compare products.json decimal price with product-page JSON-LD / og:price:amount.
    """
    fetch_html = fetch_html_fn or _default_fetch_html
    page_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}")
    try:
        html = fetch_html(page_url)
    except RateLimited as e:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="pending",
            reason=f"product page rate limited (429) during secondary cross-check: {e}",
            sample_handle=handle,
        )
    except Exception as e:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="fail",
            reason=f"secondary cross-check: product page unavailable: {e}",
            sample_handle=handle,
        )

    page_prices = _extract_page_prices(html)
    if not page_prices:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="fail",
            reason="secondary cross-check: no JSON-LD/og:price:amount on product page (.js was 404)",
            sample_handle=handle,
        )

    matched = next((p for p in page_prices if _prices_aligned(json_decimal_price, p, tol=ratio_tol)), None)
    if matched is None:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="fail",
            reason=(
                f"secondary cross-check failed: products.json={json_decimal_price} "
                f"vs page={page_prices[:5]} (.js was 404)"
            ),
            sample_handle=handle,
        )

    return _result(
        is_shopify=True,
        ratio_ok=True,
        ratio=100.0,
        collect_mode="products.json",
        status="pass",
        reason=(
            "secondary cross-check: products.json decimal + product page "
            "JSON-LD/og:price:amount aligned (.js returned 404)"
        ),
        sample_handle=handle,
    )


def probe_shopify_ratio(
    base_url: str,
    *,
    fetch_json_fn: FetchJsonFn | None = None,
    fetch_html_fn: FetchHtmlFn | None = None,
    ratio_tol: float = 0.05,
) -> ProbeResult:
    """Compare same-handle .js vs .json prices; require ~100x.

    Status is strictly pass | fail | pending.
    429 → pending (blocks write). ratio≈1 alone is NOT pass.
    Explicit .js 404 → secondary JSON-LD/og cross-check path.
    """
    fetch = fetch_json_fn or fetch_json
    list_url = join_base(base_url, "/products.json?limit=1")
    try:
        listing = fetch(list_url)
    except RateLimited as e:
        return _result(
            is_shopify=False,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="pending",
            reason=f"products.json rate limited (429): {e}",
        )
    except Exception as e:
        try:
            listing = fetch(join_base(base_url, "/collections/all/products.json?limit=1"))
        except RateLimited as e2:
            return _result(
                is_shopify=False,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="pending",
                reason=f"products.json rate limited (429): {e2}",
            )
        except Exception as e2:
            return _result(
                is_shopify=False,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason=f"products.json unavailable: {e2 or e}",
            )

    if not isinstance(listing, dict) or "products" not in listing:
        return _result(
            is_shopify=False,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="fail",
            reason="not a Shopify products.json payload",
        )

    products = listing.get("products") or []
    if not products:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="empty products.json",
        )

    product = products[0]
    handle = product.get("handle")
    variants = product.get("variants") or []
    if not handle or not variants:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="missing handle/variants",
        )

    json_price = price_from_json(variants[0].get("price"))
    if json_price is None or json_price <= 0:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="invalid json price",
        )

    try:
        raw_json = float(variants[0].get("price"))
    except (TypeError, ValueError):
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="non-numeric json price",
        )
    if raw_json <= 0:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode=None,
            status="fail",
            reason="raw json price <= 0",
        )

    js_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}.js")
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
            if _is_404(e):
                return probe_secondary_jsonld(
                    base_url,
                    handle=handle,
                    json_decimal_price=raw_json,
                    fetch_html_fn=fetch_html_fn,
                    ratio_tol=ratio_tol,
                )
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode="products.json",
                status="fail",
                reason=f".js probe failed: {e}",
                sample_handle=handle,
            )
        except Exception as e:
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode="products.json",
                status="fail",
                reason=f".js probe error: {e}",
                sample_handle=handle,
            )

    if isinstance(js_err, RateLimited) or (js_err is not None and "429" in str(js_err)):
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="pending",
            reason=f".js rate limited (429); write blocked until re-probe: {js_err}",
            sample_handle=handle,
        )
    if js_err is not None or js_payload is None:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason=f".js probe error: {js_err}",
            sample_handle=handle,
        )

    if _looks_html(js_payload) or not isinstance(js_payload, dict):
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason=".js returned HTML/non-JSON",
            sample_handle=handle,
        )

    js_variants = js_payload.get("variants") or []
    if not js_variants:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason=".js missing variants",
            sample_handle=handle,
        )

    js_price = price_from_js(js_variants[0].get("price"))
    if js_price is None or js_price <= 0:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="invalid .js price",
            sample_handle=handle,
        )

    try:
        raw_js = float(js_variants[0].get("price"))
    except (TypeError, ValueError):
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="non-numeric .js price",
            sample_handle=handle,
        )

    ratio = raw_js / raw_json
    # Strict C7: only classic ~100x (cents vs dollars) counts as pass.
    if abs(ratio - 100.0) / 100.0 <= ratio_tol:
        return _result(
            is_shopify=True,
            ratio_ok=True,
            ratio=ratio,
            collect_mode="products.js",
            status="pass",
            reason=None,
            sample_handle=handle,
        )

    return _result(
        is_shopify=True,
        ratio_ok=False,
        ratio=ratio,
        collect_mode=None,
        status="fail",
        reason=f"ratio {ratio:.4f} not ~100 (js={raw_js}, json={raw_json})",
        sample_handle=handle,
    )
