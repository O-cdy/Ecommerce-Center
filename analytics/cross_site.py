from __future__ import annotations

import json
import re
from typing import Any

from storage.repository import Repository

_WS = re.compile(r"\s+")


def normalize_option_key(raw: Any) -> str:
    """Case/whitespace-insensitive option fingerprint for L1 matching."""
    if raw is None or raw == "":
        return ""
    obj: Any = raw
    if isinstance(raw, str):
        s = raw.strip()
        if not s:
            return ""
        if s.startswith("{") or s.startswith("["):
            try:
                obj = json.loads(s)
            except Exception:
                return _WS.sub("", s).casefold()
        else:
            return _WS.sub("", s).casefold()
    if isinstance(obj, dict):
        parts = []
        for k in sorted(obj.keys()):
            v = obj.get(k)
            if v is None:
                continue
            t = str(v).strip()
            if not t or t.casefold() == "default title":
                continue
            parts.append(_WS.sub("", t).casefold())
        return "|".join(parts)
    if isinstance(obj, list):
        parts = []
        for v in obj:
            if v is None:
                continue
            t = str(v).strip()
            if not t or t.casefold() == "default title":
                continue
            parts.append(_WS.sub("", t).casefold())
        return "|".join(parts)
    return _WS.sub("", str(obj)).casefold()


def find_cross_site(
    repo: Repository,
    *,
    project_id: str,
    variant_id: str,
) -> list[dict[str, Any]]:
    """
    Cross-site matches with honest L1/L2 tiers:
    - L1: same SKU, or same handle + identical option_key
    - L2: same handle but different option_key (reference only)
    """
    row = repo.conn.execute(
        """
        SELECT v.id, v.sku, v.site_id, v.option_values, p.handle, p.title, s.brand, s.region, s.base_url,
               l.price, l.compare_at_price, l.available, l.currency, l.captured_at
        FROM variants v
        JOIN products p ON p.id = v.product_id
        JOIN sites s ON s.id = v.site_id
        LEFT JOIN variant_latest l ON l.variant_id = v.id
        WHERE v.id=? AND v.project_id=?
        """,
        (variant_id, project_id),
    ).fetchone()
    if not row:
        return []
    sku = (row["sku"] or "").strip()
    handle = row["handle"]
    site_id = row["site_id"]
    self_key = normalize_option_key(row["option_values"])
    seen: set[str] = set()
    matches: list[dict[str, Any]] = []

    def _push(o: dict[str, Any], match_by: str, tier: str) -> None:
        vid = o.get("variant_id") or ""
        if not vid or vid in seen:
            return
        seen.add(vid)
        matches.append(
            {
                **o,
                "match_by": match_by,
                "match_tier": tier,
                "option_key": normalize_option_key(o.get("option_values")),
            }
        )

    if sku:
        others = repo.conn.execute(
            """
            SELECT v.id AS variant_id, v.sku, v.site_id, v.option_values, p.handle, p.title,
                   s.brand, s.region, s.base_url,
                   l.price, l.compare_at_price, l.available, l.currency, l.captured_at
            FROM variants v
            JOIN products p ON p.id = v.product_id
            JOIN sites s ON s.id = v.site_id
            LEFT JOIN variant_latest l ON l.variant_id = v.id
            WHERE v.project_id=? AND v.site_id!=? AND TRIM(COALESCE(v.sku,''))=?
            LIMIT 400
            """,
            (project_id, site_id, sku),
        ).fetchall()
        for o in others:
            _push(dict(o), "sku", "l1")

    if handle:
        others = repo.conn.execute(
            """
            SELECT v.id AS variant_id, v.sku, v.site_id, v.option_values, p.handle, p.title,
                   s.brand, s.region, s.base_url,
                   l.price, l.compare_at_price, l.available, l.currency, l.captured_at
            FROM variants v
            JOIN products p ON p.id = v.product_id
            JOIN sites s ON s.id = v.site_id
            LEFT JOIN variant_latest l ON l.variant_id = v.id
            WHERE v.project_id=? AND v.site_id!=? AND p.handle=?
            LIMIT 400
            """,
            (project_id, site_id, handle),
        ).fetchall()
        for o in others:
            d = dict(o)
            ok = normalize_option_key(d.get("option_values"))
            tier = "l1" if ok and ok == self_key else "l2"
            # Same SKU already pushed as L1; skip duplicates
            _push(d, "handle", tier)

    def _rank(m: dict[str, Any]) -> tuple:
        tier_ord = 0 if m.get("match_tier") == "l1" else 1
        return (tier_ord, m.get("variant_id") or "")

    matches.sort(key=_rank)
    return matches
