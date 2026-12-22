from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps import get_repo
from app.worker import request_job_cancel
from storage.repository import Repository

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

ACTIVE_JOB_STATUSES = {"queued", "running", "cancelling"}
TERMINAL_JOB_STATUSES = {"成功", "失败", "partial", "未执行", "cancelled", "ok", "failed"}


class JobIn(BaseModel):
    project_id: str
    data_type: str = Field("price", pattern="^(price|seo|probe)$")
    site_ids: list[str] = Field(default_factory=list)


def _reject_if_active(repo: Repository, project_id: str, data_type: str) -> None:
    active = repo.find_active_job(project_id, data_type)
    if active:
        raise HTTPException(409, "该项目已有进行中的同类任务，请等待完成或先取消")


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
    _reject_if_active(repo, body.project_id, body.data_type)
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


@router.get("/{job_id}")
def get_job(job_id: str, repo: Repository = Depends(get_repo)):
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    runs = repo.list_job_site_runs(job_id)
    payload = {"job": job, "site_runs": runs}
    if not runs:
        payload["site_runs_absent_code"] = "no_site_runs"
        payload["site_runs_absent_created_at"] = job.get("created_at") or None
        payload["site_runs_absent"] = {
            "code": "no_site_runs",
            "created_at": job.get("created_at") or None,
            "products_seen": job.get("products_seen"),
            "variants_seen": job.get("variants_seen"),
            "ok_site_count": job.get("ok_site_count"),
            "failed_site_count": job.get("failed_site_count"),
        }
    return payload


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, repo: Repository = Depends(get_repo)):
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(404, "任务不存在")
    status = str(job.get("status") or "")
    if status == "queued":
        if not repo.cas_job_status(job_id, "queued", "cancelled", finished=True):
            raise HTTPException(409, "任务状态已变化，无法取消")
        return {"ok": True, "job": repo.get_job(job_id)}
    if status == "running":
        if not repo.cas_job_status(job_id, "running", "cancelling"):
            raise HTTPException(409, "任务状态已变化，无法取消")
        request_job_cancel(job_id)
        return {"ok": True, "job": repo.get_job(job_id)}
    if status == "cancelling":
        raise HTTPException(409, "任务正在取消中")
    raise HTTPException(409, "任务已结束，不能取消")


@router.post("/{job_id}/retry-failed")
def retry_failed(job_id: str, repo: Repository = Depends(get_repo)):
    job = repo.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    project_id = job.get("project_id")
    if not project_id or not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    _reject_if_active(repo, project_id, "price")
    retry_ids: list[str] = []
    for run in repo.list_job_site_runs(job_id):
        if run.get("status") not in ("failed", "deferred"):
            continue
        site = repo.get_site(run["site_id"])
        if not site:
            continue
        if site.get("enabled") and site.get("probe_status") == "pass":
            retry_ids.append(site["id"])
    if not retry_ids:
        raise HTTPException(400, "no failed sites to retry")
    new_id = repo.create_job(
        project_id=project_id,
        data_type="price",
        status="queued",
        scope={"site_ids": retry_ids, "trigger": "retry_failed", "source_job_id": job_id},
    )
    return {"ok": True, "job_id": new_id, "site_ids": retry_ids}
