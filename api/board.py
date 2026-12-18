from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from analytics.filters import QueryFilter
from analytics.query import BoardQueryService
from api.deps import get_repo
from storage.repository import Repository

router = APIRouter(prefix="/api/projects/{project_id}", tags=["board"])


def _parse_bool(v: str | None) -> bool | None:
    if v is None or v == "":
        return None
    return v.lower() in ("1", "true", "yes", "on")


def _base_filter(
    *,
    days: int | None,
    brand: str | None,
    site_id: str | None,
    region: str | None = None,
    market: str | None = None,
    q: str | None,
    promo: str | None,
    available: str | None,
    ever_available: str | None,
    price_min: float | None,
    price_max: float | None,
    kpi: str | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
    display: str = "native",
    window: str = "30",
    group_by: str = "none",
) -> QueryFilter:
    brands = [b.strip() for b in (brand or "").split(",") if b.strip()]
    sites = [s.strip() for s in (site_id or "").split(",") if s.strip()]
    regions = [r.strip() for r in (region or "").split(",") if r.strip()]
    return QueryFilter(
        days=days,
        brands=brands,
        site_ids=sites,
        regions=regions,
        market=(market or "").strip() or None,
        price_min_base=price_min,
        price_max_base=price_max,
        q=q,
        promo=_parse_bool(promo),
        available=_parse_bool(available),
        ever_available=_parse_bool(ever_available),
        kpi=kpi,
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
        display_mode=display,
        window=window,
        group_by=group_by or "none",
    )


@router.get("/overview")
def overview(
    project_id: str,
    days: int | None = 7,
    brand: str | None = None,
    site_id: str | None = None,
    region: str | None = None,
    market: str | None = None,
    q: str | None = None,
    promo: str | None = None,
    available: str | None = None,
    ever_available: str | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
    repo: Repository = Depends(get_repo),
):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    flt = _base_filter(
        days=days,
        brand=brand,
        site_id=site_id,
        region=region,
        market=market,
        q=q,
        promo=promo,
        available=available,
        ever_available=ever_available,
        price_min=price_min,
        price_max=price_max,
    )
    return BoardQueryService(repo).overview(project_id, flt)


@router.get("/skus")
def list_skus(
    project_id: str,
    days: int | None = 7,
    brand: str | None = None,
    site_id: str | None = None,
    region: str | None = None,
    market: str | None = None,
    q: str | None = None,
    promo: str | None = None,
    available: str | None = None,
    ever_available: str | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
    kpi: str | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
    display: str = "native",
    group_by: str = "none",
    repo: Repository = Depends(get_repo),
):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    if limit not in (50, 100, 200):
        limit = 50
    if offset < 0:
        offset = 0
    flt = _base_filter(
        days=days,
        brand=brand,
        site_id=site_id,
        region=region,
        market=market,
        q=q,
        promo=promo,
        available=available,
        ever_available=ever_available,
        price_min=price_min,
        price_max=price_max,
        kpi=kpi,
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
        display=display,
        group_by=group_by,
    )
    return BoardQueryService(repo).skus(project_id, flt)


@router.get("/products/{product_id}/variants")
def list_product_variants(
    project_id: str,
    product_id: str,
    days: int | None = 7,
    brand: str | None = None,
    site_id: str | None = None,
    region: str | None = None,
    market: str | None = None,
    q: str | None = None,
    promo: str | None = None,
    available: str | None = None,
    kpi: str | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int = 15,
    offset: int = 0,
    display: str = "native",
    repo: Repository = Depends(get_repo),
):
    """Shared by product-group expand (pass board filters) and drawer ladder (omit filters)."""
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    if offset < 0:
        offset = 0
    lim = max(1, min(50, int(limit or 15)))
    flt = _base_filter(
        days=days,
        brand=brand,
        site_id=site_id,
        region=region,
        market=market,
        q=q,
        promo=promo,
        available=available,
        ever_available=None,
        price_min=None,
        price_max=None,
        kpi=kpi,
        sort=sort,
        order=order,
        limit=50,
        offset=offset,
        display=display,
        group_by="none",
    )
    flt.limit = lim
    return BoardQueryService(repo).product_variants(project_id, product_id, flt)


@router.get("/skus/{variant_id}")
def sku_detail(
    project_id: str,
    variant_id: str,
    window: str = Query("30"),
    days: int | None = 7,
    repo: Repository = Depends(get_repo),
):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    flt = QueryFilter(window=window, days=days)
    detail = BoardQueryService(repo).sku_detail(project_id, variant_id, flt)
    if not detail:
        raise HTTPException(404, "sku not found")
    return detail
