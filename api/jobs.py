from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps import get_repo
from storage.repository import Repository

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class JobIn(BaseModel):
    project_id: str
    data_type: str = Field("price", pattern="^(price|seo|probe)$")
    site_ids: list[str] = Field(default_factory=list)


@router.get("")
def list_jobs(
    project_id: str | None = None,
    limit: int = 50,
    repo: Repository = Depends(get_repo),
):
    return {"jobs": repo.list_jobs(project_id, limit=limit)}


@router.post("")
def create_job(body: JobIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(body.project_id):
        raise HTTPException(404, "project not found")
    site_ids = body.site_ids
    if not site_ids:
        site_ids = [s["id"] for s in repo.list_sites(body.project_id) if s.get("enabled")]
    jid = repo.create_job(
        project_id=body.project_id,
        data_type=body.data_type,
        status="queued",
        scope={"site_ids": site_ids, "trigger": "manual"},
    )
    return {"ok": True, "job_id": jid}
