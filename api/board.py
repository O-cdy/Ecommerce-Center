from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.deps import get_repo

router = APIRouter(prefix="/api/projects/{project_id}", tags=["board"])


@router.get("/skus")
def list_skus(
    project_id: str,
    site_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    if limit not in (50, 100, 200):
        limit = 50
    if offset < 0:
        offset = 0
    total = repo.count_latest_skus(project_id, site_id=site_id)
    rows = repo.list_latest_skus(project_id, site_id=site_id, limit=limit, offset=offset)
    return {"skus": rows, "count": len(rows), "total": total, "limit": limit, "offset": offset}


@router.get("/skus/{variant_id}")
def sku_detail(project_id: str, variant_id: str):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    detail = repo.get_variant_detail(project_id, variant_id)
    if not detail:
        raise HTTPException(404, "sku not found")
    return detail
