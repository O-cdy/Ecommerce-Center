from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps import get_repo
from collectors.price.rate_limit import PROFILES, profile_catalog
from storage.repository import Repository

router = APIRouter(prefix="/api/collect-settings", tags=["settings"])

PROFILES_OK = set(PROFILES)
CATCH_UP_OK = {"once_if_missed", "skip"}


class SettingsPatch(BaseModel):
    daily_hour: int | None = None
    daily_minute: int | None = None
    profile: str | None = None
    catch_up: str | None = None


@router.get("")
def get_settings(repo: Repository = Depends(get_repo)):
    settings = repo.get_collect_settings()
    return {
        "settings": {
            "daily_hour": settings["daily_hour"],
            "daily_minute": settings["daily_minute"],
            "profile": settings["profile"],
            "catch_up": settings["catch_up"],
            "updated_at": settings["updated_at"],
        },
        "profiles": profile_catalog(),
        "guards": {
            "rate_limit_always_on": True,
            "http_429_always_handled": True,
            "raw_delay_input": False,
        },
    }


@router.patch("")
def patch_settings(body: SettingsPatch, repo: Repository = Depends(get_repo)):
    payload = body.model_dump(exclude_unset=True) if hasattr(body, "model_dump") else body.dict(exclude_unset=True)
    if "profile" in payload and payload["profile"] not in PROFILES_OK:
        raise HTTPException(400, "profile must be conservative|balanced|smoke")
    if "catch_up" in payload and payload["catch_up"] not in CATCH_UP_OK:
        raise HTTPException(400, "catch_up must be once_if_missed|skip")
    if "daily_hour" in payload and not (0 <= int(payload["daily_hour"]) <= 23):
        raise HTTPException(400, "daily_hour must be 0-23")
    if "daily_minute" in payload and not (0 <= int(payload["daily_minute"]) <= 59):
        raise HTTPException(400, "daily_minute must be 0-59")
    updated = repo.update_collect_settings(**payload)
    return {"ok": True, "settings": updated}
