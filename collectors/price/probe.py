from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urljoin

from collectors.price.http import FetchError, RateLimited, fetch_bytes, fetch_json, join_base
from collectors.price.normalize import (
    normalize_currency_code,
    price_from_js,
    price_from_json,
    validate_shopify_price_string,
)

FetchJsonFn = Callable[[str], Any]
FetchHtmlFn = Callable[[str], str]

METHOD_JS_100X = "js_json_100x"
METHOD_PRODUCTS_JSON = "products_json_verified"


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
    probe_method: str | None = None


def _clean_reason(text: str | None, *, limit: int = 280) -> str | None:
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
    probe_method: str | None = None,
) -> ProbeResult:
    return ProbeResult(
        is_shopify=is_shopify,
        ratio_ok=ratio_ok,
        ratio=ratio,
        collect_mode=collect_mode,
        status=status,
        reason=_clean_reason(reason),
        currency=normalize_currency_code(currency),
        sample_handle=sample_handle,
        probe_method=probe_method,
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


def resolve_currency(
    base_url: str,
    *,
    currency_hint: str | None = None,
    fetch_json_fn: FetchJsonFn | None = None,
) -> tuple[str | None, str | None]:
    """Return (currency, error_reason). Never invent currency."""
    hinted = normalize_currency_code(currency_hint)
    if hinted:
        return hinted, None
    fetch = fetch_json_fn or fetch_json
    try:
        meta = fetch(join_base(base_url, "/meta.json"))
    except RateLimited as e:
        return None, f"meta.json rate limited (429): {e}"
    except Exception as e:
        return None, f"meta.json unavailable: {e}"
    if not isinstance(meta, dict):
        return None, "meta.json not an object"
    code = normalize_currency_code(meta.get("currency") or meta.get("currency_code"))
    if not code:
        return None, "meta.json missing currency"
    return code, None


def _extract_page_prices(html: str) -> list[float]:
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
        out.extend(_prices_from_offers(node.get("offers")))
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


def probe_shopify_ratio(
    base_url: str,
    *,
    currency_hint: str | None = None,
    fetch_json_fn: FetchJsonFn | None = None,
    fetch_html_fn: FetchHtmlFn | None = None,
    ratio_tol: float = 0.05,
) -> ProbeResult:
    """主源契约 + 币种硬门禁 + .js 强交叉核验（Best-Effort）。

    Hard gates (all required for pass):
      1) products.json?limit=1 OK with valid variant price string
      2) currency non-empty (hint or meta.json) — never invent
      3) price string format matches currency class

    Cross-check:
      - .js 200 + ~100x → pass method=js_json_100x
      - .js 200 + unit contradiction → hard fail
      - .js 429/404 + hard gates OK → pass method=products_json_verified (no forged 100x)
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

    currency, cur_err = resolve_currency(base_url, currency_hint=currency_hint, fetch_json_fn=fetch)
    if not currency:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="pending",
            reason=f"currency hard-gate failed: {cur_err}",
            sample_handle=handle,
        )

    raw_price = variants[0].get("price")
    ok_fmt, fmt_err = validate_shopify_price_string(raw_price, currency)
    if not ok_fmt:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="pending",
            reason=f"price format hard-gate failed: {fmt_err}",
            currency=currency,
            sample_handle=handle,
        )

    json_cents = price_from_json(raw_price)
    if json_cents is None or json_cents < 0:
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="invalid json price after normalize",
            currency=currency,
            sample_handle=handle,
        )

    try:
        raw_json = float(raw_price)
    except (TypeError, ValueError):
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=None,
            collect_mode="products.json",
            status="fail",
            reason="non-numeric json price",
            currency=currency,
            sample_handle=handle,
        )

    # --- Best-effort .js strong cross-check ---
    js_url = urljoin(base_url.rstrip("/") + "/", f"products/{handle}.js")
    time.sleep(0.5)
    js_payload = None
    js_err: Exception | None = None
    for attempt in range(2):
        try:
            js_payload = fetch(js_url)
            js_err = None
            break
        except RateLimited as e:
            js_err = e
            time.sleep(2.0 * (attempt + 1))
        except FetchError as e:
            js_err = e
            break
        except Exception as e:
            js_err = e
            break

    if js_payload is not None and not isinstance(js_err, Exception):
        if _looks_html(js_payload) or not isinstance(js_payload, dict):
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason=".js returned HTML/non-JSON (unit contradiction / bad payload)",
                currency=currency,
                sample_handle=handle,
            )
        js_variants = js_payload.get("variants") or []
        if not js_variants:
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason=".js missing variants",
                currency=currency,
                sample_handle=handle,
            )
        try:
            raw_js = float(js_variants[0].get("price"))
        except (TypeError, ValueError):
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason="non-numeric .js price",
                currency=currency,
                sample_handle=handle,
            )
        if raw_json <= 0:
            return _result(
                is_shopify=True,
                ratio_ok=False,
                ratio=None,
                collect_mode=None,
                status="fail",
                reason="raw json price <= 0",
                currency=currency,
                sample_handle=handle,
            )
        ratio = raw_js / raw_json
        if abs(ratio - 100.0) / 100.0 <= ratio_tol:
            return _result(
                is_shopify=True,
                ratio_ok=True,
                ratio=ratio,
                collect_mode="products.js",
                status="pass",
                reason=f"method={METHOD_JS_100X}; currency={currency}",
                currency=currency,
                sample_handle=handle,
                probe_method=METHOD_JS_100X,
            )
        # Real unit contradiction on 200 response → hard fail
        return _result(
            is_shopify=True,
            ratio_ok=False,
            ratio=ratio,
            collect_mode=None,
            status="fail",
            reason=f"js/json unit contradiction ratio={ratio:.4f} (js={raw_js}, json={raw_json})",
            currency=currency,
            sample_handle=handle,
        )

    # .js unavailable: 429 / 404 / other — if hard gates passed, products_json_verified
    if isinstance(js_err, RateLimited) or (js_err is not None and "429" in str(js_err)):
        note = f"method={METHOD_PRODUCTS_JSON}; .js 429; currency={currency}; no forged 100x"
        # Optional JSON-LD note on soft path (does not override pass)
        return _result(
            is_shopify=True,
            ratio_ok=True,
            ratio=None,
            collect_mode="products.json",
            status="pass",
            reason=note,
            currency=currency,
            sample_handle=handle,
            probe_method=METHOD_PRODUCTS_JSON,
        )

    if js_err is not None and _is_404(js_err):
        # Optional page corroboration — informational only; hard gates already passed
        extra = ""
        try:
            html = (fetch_html_fn or _default_fetch_html)(
                urljoin(base_url.rstrip("/") + "/", f"products/{handle}")
            )
            page_prices = _extract_page_prices(html)
            if page_prices and any(_prices_aligned(raw_json, p, tol=ratio_tol) for p in page_prices):
                extra = "; page JSON-LD/og aligned"
            elif page_prices:
                extra = f"; page prices seen={page_prices[:3]} (informational)"
        except Exception:
            extra = "; product page not checked"
        return _result(
            is_shopify=True,
            ratio_ok=True,
            ratio=None,
            collect_mode="products.json",
            status="pass",
            reason=f"method={METHOD_PRODUCTS_JSON}; .js 404; currency={currency}{extra}; no forged 100x",
            currency=currency,
            sample_handle=handle,
            probe_method=METHOD_PRODUCTS_JSON,
        )

    # Other .js errors with hard gates OK → still products_json_verified pass
    return _result(
        is_shopify=True,
        ratio_ok=True,
        ratio=None,
        collect_mode="products.json",
        status="pass",
        reason=f"method={METHOD_PRODUCTS_JSON}; .js unavailable ({js_err}); currency={currency}; no forged 100x",
        currency=currency,
        sample_handle=handle,
        probe_method=METHOD_PRODUCTS_JSON,
    )


# Back-compat alias used by older imports/tests
def probe_secondary_jsonld(*args, **kwargs):
    raise RuntimeError("probe_secondary_jsonld superseded by products_json_verified hard-gate path")
