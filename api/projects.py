from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.deps import get_repo

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectIn(BaseModel):
    id: str = Field(..., min_length=1)
    name: str
    enabled: bool = True
    base_currency: str = "USD"
    fx_mode: str = "system"


@router.get("")
def list_projects():
    repo = get_repo()
    return {"projects": repo.list_projects()}


@router.post("")
def create_project(body: ProjectIn):
    repo = get_repo()
    repo.upsert_project(body.id, body.name, enabled=body.enabled, base_currency=body.base_currency, fx_mode=body.fx_mode)
    return {"ok": True, "project": repo.get_project(body.id)}


@router.get("/{project_id}")
def get_project(project_id: str):
    repo = get_repo()
    p = repo.get_project(project_id)
    if not p:
        raise HTTPException(404, "project not found")
    return p
