from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urljoin, urlparse

FetchFn = Callable[[str], str]

HREFLANG_RE = re.compile(
    r"""<link[^>]+rel=["']alternate["'][^>]*hreflang=["']([^"']+)["'][^>]*href=["']([^"']+)["']""",
    re.I,
)
HREFLANG_RE_ALT = re.compile(
    r"""<link[^>]+hreflang=["']([^"']+)["'][^>]*rel=["']alternate["'][^>]*href=["']([^"']+)["']""",
    re.I,
)
REGION_LINK_RE = re.compile(
    r"""href=["'](https?://[^"']+|/[a-z]{2}(?:-[a-z]{2})?(?:/|"|'|\?))""",
    re.I,
)

REGION_CURRENCY = {
    "us": ("US", "USD"),
    "uk": ("UK", "GBP"),
    "gb": ("UK", "GBP"),
    "eu": ("EU", "EUR"),
    "de": ("DE", "EUR"),
    "fr": ("FR", "EUR"),
    "es": ("ES", "EUR"),
    "it": ("IT", "EUR"),
    "ie": ("IE", "EUR"),
    "nl": ("NL", "EUR"),
    "jp": ("JP", "JPY"),
    "ca": ("CA", "CAD"),
    "au": ("AU", "AUD"),
    "kr": ("KR", "KRW"),
    "br": ("BR", "BRL"),
    "cl": ("CL", "CLP"),
    "mx": ("MX", "MXN"),
    "ng": ("NG", "NGN"),
    "sa": ("SA", "SAR"),
    "ph": ("PH", "PHP"),
    "za": ("ZA", "ZAR"),
    "sg": ("SG", "SGD"),
    "nz": ("NZ", "NZD"),
    "hk": ("HK", "HKD"),
    "cn": ("CN", "CNY"),
}

CCTLD_REGION = {
    "co.uk": ("UK", "GBP"),
    "com.au": ("AU", "AUD"),
    "com.br": ("BR", "BRL"),
    "co.jp": ("JP", "JPY"),
    "com.mx": ("MX", "MXN"),
    "uk": ("UK", "GBP"),
    "au": ("AU", "AUD"),
    "jp": ("JP", "JPY"),
    "eu": ("EU", "EUR"),
    "ca": ("CA", "CAD"),
    "de": ("DE", "EUR"),
    "fr": ("FR", "EUR"),
    "es": ("ES", "EUR"),
    "it": ("IT", "EUR"),
    "br": ("BR", "BRL"),
    "cl": ("CL", "CLP"),
    "mx": ("MX", "MXN"),
    "kr": ("KR", "KRW"),
    "ng": ("NG", "NGN"),
    "sa": ("SA", "SAR"),
    "ph": ("PH", "PHP"),
    "za": ("ZA", "ZAR"),
}


@dataclass(frozen=True)
class SiteCandidate:
    url: str
    form: str
    region: str | None
    currency: str | None
    hreflang: str | None = None


def normalize_base_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        raise ValueError("base_url empty")
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = "https://" + raw
    parsed = urlparse(raw)
    if not parsed.netloc:
        raise ValueError(f"invalid base_url: {url}")
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _region_from_token(token: str) -> tuple[str | None, str | None]:
    t = token.lower().replace("_", "-")
    if "-" in t:
        t = t.split("-")[-1]
    if t in REGION_CURRENCY:
        return REGION_CURRENCY[t]
    return None, None


def _region_from_host(host: str) -> tuple[str | None, str | None]:
    h = host.lower()
    for tld, pair in sorted(CCTLD_REGION.items(), key=lambda x: -len(x[0])):
        if h.endswith("." + tld) or h == tld:
            return pair
    return None, None


def _classify(root_host: str, url: str) -> SiteCandidate | None:
    try:
        base = normalize_base_url(url)
    except ValueError:
        return None
    parsed = urlparse(base)
    host = parsed.netloc.lower()
    path = parsed.path.strip("/")
    root = root_host.lower().lstrip(".")

    region = None
    currency = None
    if path:
        form = "子路径"
        first = path.split("/")[0]
        region, currency = _region_from_token(first)
    elif host != root and host.endswith("." + root):
        sub = host[: -(len(root) + 1)]
        form = "子域名"
        region, currency = _region_from_token(sub.split(".")[0])
    else:
        form = "独立域" if host != root else "根域"
        parts = host.split(".")
        if len(parts) > 2:
            region, currency = _region_from_token(parts[0])
        if not region:
            region, currency = _region_from_host(host)

    return SiteCandidate(url=base, form=form, region=region, currency=currency)


def discover_sites(
    root_domain: str,
    *,
    brand: str = "",
    html: str | None = None,
    fetch: FetchFn | None = None,
) -> list[SiteCandidate]:
    """Discover multi-form sites from homepage hreflang / region links."""
    root = root_domain.strip().lower().replace("https://", "").replace("http://", "").strip("/")
    root_host = root.split("/")[0]
    if html is None:
        if fetch is None:
            raise ValueError("html or fetch required")
        html = fetch(f"https://{root_host}/")

    found: dict[str, SiteCandidate] = {}

    def add(url: str, hreflang: str | None = None) -> None:
        abs_url = urljoin(f"https://{root_host}/", url)
        cand = _classify(root_host, abs_url)
        if not cand:
            return
        if hreflang and not cand.region:
            region, currency = _region_from_token(hreflang)
            cand = SiteCandidate(
                url=cand.url,
                form=cand.form,
                region=region or cand.region,
                currency=currency or cand.currency,
                hreflang=hreflang,
            )
        elif hreflang:
            cand = SiteCandidate(
                url=cand.url,
                form=cand.form,
                region=cand.region,
                currency=cand.currency,
                hreflang=hreflang,
            )
        prev = found.get(cand.url)
        if prev is None or (cand.region and not prev.region):
            found[cand.url] = cand

    for rx in (HREFLANG_RE, HREFLANG_RE_ALT):
        for lang, href in rx.findall(html or ""):
            if lang.lower() == "x-default":
                continue
            add(href, hreflang=lang)

    for href in REGION_LINK_RE.findall(html or ""):
        if href.startswith("http://") or href.startswith("https://"):
            add(href)
        elif href.startswith("/") and re.match(r"^/[a-z]{2}(/|$)", href, re.I):
            add(href)

    add(f"https://{root_host}/")
    _ = brand
    return sorted(found.values(), key=lambda c: (c.form, c.url))
