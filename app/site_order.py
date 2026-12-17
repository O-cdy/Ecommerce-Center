from __future__ import annotations

from typing import Any


def interleave_by_brand(sites: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Round-robin sites across brands to avoid hammering one CDN."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for s in sites:
        brand = (s.get("brand") or "").strip() or "_"
        if brand not in buckets:
            buckets[brand] = []
            order.append(brand)
        buckets[brand].append(s)
    out: list[dict[str, Any]] = []
    while any(buckets[b] for b in order):
        for b in order:
            if buckets[b]:
                out.append(buckets[b].pop(0))
    return out


def interleave_site_ids(repo, site_ids: list[str]) -> list[str]:
    sites = []
    for sid in site_ids:
        s = repo.get_site(sid)
        if s:
            sites.append(s)
        else:
            sites.append({"id": sid, "brand": "_"})
    return [s["id"] for s in interleave_by_brand(sites)]
