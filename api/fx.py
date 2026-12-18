from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analytics.cache import invalidate
from api.deps import get_repo
from fx.service import FxService
from storage.repository import Repository

router = APIRouter(tags=["fx"])


class ManualFxIn(BaseModel):
    rates: dict[str, float | str] = Field(..., min_length=1)
    as_of: str | None = None


@router.get("/api/fx")
def get_fx(project_id: str | None = None, repo: Repository = Depends(get_repo)):
    if project_id:
        if not repo.get_project(project_id):
            raise HTTPException(404, "project not found")
        svc = FxService(repo)
        return svc.current_meta(project_id)
    latest = repo.get_latest_fx()
    if not latest:
        return {"base": "USD", "as_of": "", "version": "", "source": "", "rates": {}}
    rates = latest.get("rates_json")
    if isinstance(rates, str):
        import json

        rates = json.loads(rates)
    return {
        "base": latest.get("base_currency"),
        "as_of": latest.get("as_of_date") or "",
        "version": latest.get("version") or "",
        "source": latest.get("source") or "",
        "rates": rates or {},
    }


@router.post("/api/fx/sync")
def sync_fx(base: str = "USD", repo: Repository = Depends(get_repo)):
    svc = FxService(repo)
    snap = svc.sync_daily(base=base)
    invalidate()
    return {
        "ok": True,
        "base": snap.base,
        "as_of": snap.as_of,
        "version": snap.version,
        "source": snap.source,
        "rates": {k: float(v) for k, v in snap.rates.items()},
    }


@router.put("/api/projects/{project_id}/fx/manual")
def put_manual_fx(project_id: str, body: ManualFxIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    svc = FxService(repo)
    try:
        snap = svc.put_manual(project_id, body.rates, as_of=body.as_of)
    except Exception as e:
        raise HTTPException(400, str(e)) from e
    invalidate(project_id)
    return {
        "ok": True,
        "base": snap.base,
        "as_of": snap.as_of,
        "version": snap.version,
        "source": snap.source,
        "rates": {k: float(v) for k, v in snap.rates.items()},
    }
