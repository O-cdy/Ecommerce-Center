from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from analytics.cache import invalidate
from api.deps import get_repo
from app.worker import business_date_today
from storage.repository import Repository
from collectors.price.probe import probe_shopify_ratio
from discovery.fetch import fetch_text
from discovery.root_domain import classify_site_url, discover_sites, normalize_base_url

router = APIRouter(prefix="/api/projects/{project_id}/sites", tags=["sites"])


class SiteIn(BaseModel):
    brand: str
    base_url: str
    region: str | None = None
    form: str | None = None
    currency: str | None = None
    enabled: bool = False


class DiscoverIn(BaseModel):
    brand: str = ""
    root_domain: str


class BatchIn(BaseModel):
    brand: str
    sites: list[SiteIn]


@router.get("")
def list_sites(project_id: str, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    bday = business_date_today()
    sites = repo.list_sites(project_id)
    status_map = repo.site_collect_status_map(project_id, bday)
    for s in sites:
        extra = status_map.get(s["id"])
        if extra:
            s.update(extra)
    return {"sites": sites}


@router.get("/export")
def export_sites(project_id: str, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    from datetime import datetime, timezone

    sites = []
    for s in repo.list_sites(project_id):
        sites.append(
            {
                "brand": s.get("brand") or "",
                "base_url": s.get("base_url") or "",
                "region": s.get("region") or "",
                "form": s.get("form") or "",
                "currency": s.get("currency") or "",
                "enabled": bool(s.get("enabled")),
            }
        )
    return {
        "schema": "shop-intel.sites.v1",
        "exported_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "project_id": project_id,
        "sites": sites,
    }


class SitesImportIn(BaseModel):
    sites: list[dict] = Field(default_factory=list)


@router.post("/import")
def import_sites(project_id: str, body: SitesImportIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    inserted = updated = unchanged = skipped = 0
    existing = {normalize_base_url(s["base_url"]): s for s in repo.list_sites(project_id)}
    for raw in body.sites or []:
        url = (raw.get("base_url") or "").strip()
        if not url:
            skipped += 1
            continue
        try:
            base = normalize_base_url(url)
        except Exception:
            skipped += 1
            continue
        brand = (raw.get("brand") or "").strip() or "Unknown"
        region = raw.get("region")
        form = raw.get("form")
        currency = raw.get("currency")
        prev = existing.get(base)
        if prev is None:
            meta = classify_site_url(base)
            repo.upsert_site(
                site_id=None,
                project_id=project_id,
                brand=brand,
                base_url=base,
                region=region if region not in (None, "") else (meta.region if meta else None),
                form=form if form not in (None, "") else None,
                currency=currency if currency not in (None, "") else (meta.currency if meta else None),
                enabled=False,
            )
            inserted += 1
            existing[base] = {"base_url": base}
            continue
        same = (
            (prev.get("brand") or "") == brand
            and (prev.get("region") or "") == (region or "")
            and (prev.get("form") or "") == (form or prev.get("form") or "")
            and (prev.get("currency") or "") == (currency or "")
        )
        if same:
            unchanged += 1
            continue
        repo.upsert_site(
            site_id=prev["id"],
            project_id=project_id,
            brand=brand,
            base_url=prev["base_url"],
            region=region if region not in (None, "") else prev.get("region"),
            form=form if form not in (None, "") else (prev.get("form") or "独立域"),
            currency=currency if currency not in (None, "") else prev.get("currency"),
            enabled=bool(prev.get("enabled")),
        )
        updated += 1
    invalidate(project_id)
    return {"inserted": inserted, "updated": updated, "unchanged": unchanged, "skipped": skipped}


@router.post("")
def add_site(project_id: str, body: SiteIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    base = normalize_base_url(body.base_url)
    meta = classify_site_url(base)
    sid = repo.upsert_site(
        site_id=None,
        project_id=project_id,
        brand=body.brand,
        base_url=base,
        region=body.region if body.region is not None else (meta.region if meta else None),
        form=body.form,
        currency=body.currency if body.currency is not None else (meta.currency if meta else None),
        enabled=body.enabled,
    )
    return {"ok": True, "site": repo.get_site(sid)}


@router.post("/discover")
def discover(project_id: str, body: DiscoverIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    try:
        cands = discover_sites(body.root_domain, brand=body.brand, fetch=fetch_text)
    except Exception as e:
        raise HTTPException(400, f"discover failed: {e}") from e
    existing = {normalize_base_url(s["base_url"]) for s in repo.list_sites(project_id)}
    return {
        "candidates": [
            {
                "url": c.url,
                "form": c.form,
                "region": c.region,
                "currency": c.currency,
                "hreflang": c.hreflang,
                "already_in_project": normalize_base_url(c.url) in existing,
            }
            for c in cands
        ]
    }


@router.post("/batch")
def batch_add(project_id: str, body: BatchIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    created = []
    for s in body.sites:
        base = normalize_base_url(s.base_url)
        meta = classify_site_url(base)
        sid = repo.upsert_site(
            site_id=None,
            project_id=project_id,
            brand=body.brand or s.brand,
            base_url=base,
            region=s.region if s.region is not None else (meta.region if meta else None),
            form=s.form,
            currency=s.currency if s.currency is not None else (meta.currency if meta else None),
            enabled=False,
        )
        created.append(repo.get_site(sid))
    return {"ok": True, "sites": created}


class SitePatch(BaseModel):
    brand: str | None = None
    region: str | None = None
    form: str | None = None
    currency: str | None = None
    enabled: bool | None = None
    base_url: str | None = None


class BatchActionIn(BaseModel):
    action: str = Field(..., pattern="^(enable|disable|delete)$")
    site_ids: list[str] = Field(..., min_length=1)


@router.post("/batch-action")
def batch_action(project_id: str, body: BatchActionIn, repo: Repository = Depends(get_repo)):
    if not repo.get_project(project_id):
        raise HTTPException(404, "project not found")
    succeeded: list[str] = []
    skipped: list[dict] = []
    failed: list[dict] = []
    for sid in body.site_ids:
        site = repo.get_site(sid)
        if not site or site["project_id"] != project_id:
            failed.append({"id": sid, "reason": "not found"})
            continue
        try:
            if body.action == "enable":
                if site.get("probe_status") != "pass":
                    skipped.append({"id": sid, "reason": f"probe_status={site.get('probe_status')}"})
                    continue
                repo.upsert_site(
                    site_id=sid,
                    project_id=project_id,
                    brand=site["brand"],
                    base_url=site["base_url"],
                    region=site.get("region"),
                    form=site.get("form") or "独立域",
                    currency=site.get("currency"),
                    enabled=True,
                )
                succeeded.append(sid)
            elif body.action == "disable":
                repo.upsert_site(
                    site_id=sid,
                    project_id=project_id,
                    brand=site["brand"],
                    base_url=site["base_url"],
                    region=site.get("region"),
                    form=site.get("form") or "独立域",
                    currency=site.get("currency"),
                    enabled=False,
                )
                succeeded.append(sid)
            else:
                if not repo.delete_site(sid):
                    failed.append({"id": sid, "reason": "delete failed"})
                else:
                    succeeded.append(sid)
        except Exception as e:
            failed.append({"id": sid, "reason": str(e)[:200]})
    invalidate(project_id)
    return {"succeeded": succeeded, "skipped": skipped, "failed": failed}


@router.patch("/{site_id}")
def patch_site(project_id: str, site_id: str, body: SitePatch, repo: Repository = Depends(get_repo)):
    site = repo.get_site(site_id)
    if not site or site["project_id"] != project_id:
        raise HTTPException(404, "site not found")
    base = normalize_base_url(body.base_url) if body.base_url else site["base_url"]
    repo.upsert_site(
        site_id=site_id,
        project_id=project_id,
        brand=body.brand if body.brand is not None else site["brand"],
        base_url=base,
        region=body.region if body.region is not None else site.get("region"),
        form=body.form if body.form is not None else site.get("form") or "独立域",
        currency=body.currency if body.currency is not None else site.get("currency"),
        enabled=body.enabled if body.enabled is not None else bool(site.get("enabled")),
    )
    return {"ok": True, "site": repo.get_site(site_id)}


@router.delete("/{site_id}")
def remove_site(project_id: str, site_id: str, repo: Repository = Depends(get_repo)):
    site = repo.get_site(site_id)
    if not site or site["project_id"] != project_id:
        raise HTTPException(404, "site not found")
    ok = repo.delete_site(site_id)
    if not ok:
        raise HTTPException(404, "site not found")
    return {"ok": True}


@router.post("/{site_id}/probe")
def probe_site(project_id: str, site_id: str, repo: Repository = Depends(get_repo)):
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
