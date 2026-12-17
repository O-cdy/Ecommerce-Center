from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.deps import get_repo
from collectors.price.probe import probe_shopify_ratio
from discovery.fetch import fetch_text
from discovery.root_domain import discover_sites, normalize_base_url

router = APIRouter(prefix="/api/projects/{project_id}/sites", tags=["sites"])


class SiteIn(BaseModel):
    brand: str
    base_url: str
    region: str | None = None
    form: str = "独立域"
    currency: str | None = None
    enabled: bool = False


class DiscoverIn(BaseModel):
    brand: str = ""
    root_domain: str


class BatchIn(BaseModel):
    brand: str
    sites: list[SiteIn]


@router.get("")
def list_sites(project_id: str):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    return {"sites": repo.list_sites(project_id)}


@router.post("")
def add_site(project_id: str, body: SiteIn):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    base = normalize_base_url(body.base_url)
    sid = repo.upsert_site(
        site_id=None,
        project_id=project_id,
        brand=body.brand,
        base_url=base,
        region=body.region,
        form=body.form,
        currency=body.currency,
        enabled=body.enabled,
    )
    return {"ok": True, "site": repo.get_site(sid)}


@router.post("/discover")
def discover(project_id: str, body: DiscoverIn):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    try:
        cands = discover_sites(body.root_domain, brand=body.brand, fetch=fetch_text)
    except Exception as e:
        raise HTTPException(400, f"discover failed: {e}") from e
    return {
        "candidates": [
            {
                "url": c.url,
                "form": c.form,
                "region": c.region,
                "currency": c.currency,
                "hreflang": c.hreflang,
            }
            for c in cands
        ]
    }


@router.post("/batch")
def batch_add(project_id: str, body: BatchIn):
    repo = get_repo()
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    created = []
    for s in body.sites:
        base = normalize_base_url(s.base_url)
        sid = repo.upsert_site(
            site_id=None,
            project_id=project_id,
            brand=body.brand or s.brand,
            base_url=base,
            region=s.region,
            form=s.form,
            currency=s.currency,
            enabled=False,
        )
        created.append(repo.get_site(sid))
    return {"ok": True, "sites": created}


@router.post("/{site_id}/probe")
def probe_site(project_id: str, site_id: str):
    repo = get_repo()
    site = repo.get_site(site_id)
    if not site or site["project_id"] != project_id:
        raise HTTPException(404, "site not found")
    result = probe_shopify_ratio(site["base_url"], currency_hint=site.get("currency"))
    # C7: only pass enables write; pending/fail stay disabled.
    enabled = bool(result.status == "pass" and result.is_shopify)
    repo.update_site_probe(
        site_id,
        is_shopify=result.is_shopify,
        collect_mode=result.collect_mode,
        probe_status=result.status,
        probe_ratio=result.status,
        probe_reason=result.reason,
        enabled=enabled,
        currency=result.currency or site.get("currency"),
        probe_method=result.probe_method,
    )
    return {"ok": True, "probe": result.__dict__, "site": repo.get_site(site_id)}
