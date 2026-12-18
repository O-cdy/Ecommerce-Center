from __future__ import annotations

from typing import Any

from storage.repository import Repository


def find_cross_site(
    repo: Repository,
    *,
    project_id: str,
    variant_id: str,
) -> list[dict[str, Any]]:
    """Match same product across sites in project: prefer non-empty sku, else handle."""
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
    option_values = row["option_values"]
    matches: list[dict[str, Any]] = []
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
            matches.append({**dict(o), "match_by": "sku"})
    if not matches and handle:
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
            matches.append({**dict(o), "match_by": "handle"})
    # Prefer same option_values within a site when ranking (caller may re-group).
    def _rank(m: dict[str, Any]) -> tuple:
        same_opt = 0 if (m.get("option_values") or "") == (option_values or "") else 1
        return (same_opt, m.get("variant_id") or "")

    matches.sort(key=_rank)
    return matches
