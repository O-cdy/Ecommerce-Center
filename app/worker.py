from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.paths import get_db_path, get_raw_dir, ensure_data_dirs
from app.site_order import interleave_site_ids
from collectors.price.probe import probe_shopify_ratio
from collectors.price.rate_limit import get_profile, host_from_url
from collectors.registry import get_collector
from models import CollectJob
from storage.db import connect
from storage.raw_store import purge_raw
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")

_CANCEL_LOCK = threading.Lock()
_CANCEL_EVENTS: dict[str, threading.Event] = {}


def business_date_today() -> str:
    return datetime.now(SHANGHAI).date().isoformat()


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _is_429(batch) -> bool:
    if getattr(batch, "http_status", None) == 429:
        return True
    msg = (batch.error_message or "").lower()
    return "429" in msg


def _cancel_event(job_id: str) -> threading.Event:
    with _CANCEL_LOCK:
        ev = _CANCEL_EVENTS.get(job_id)
        if ev is None:
            ev = threading.Event()
            _CANCEL_EVENTS[job_id] = ev
        return ev


def request_job_cancel(job_id: str) -> None:
    _cancel_event(job_id).set()


def clear_job_cancel(job_id: str) -> None:
    with _CANCEL_LOCK:
        _CANCEL_EVENTS.pop(job_id, None)


def job_cancel_requested(repo: Repository, job_id: str) -> bool:
    if _cancel_event(job_id).is_set():
        return True
    job = repo.get_job(job_id)
    return bool(job and str(job.get("status") or "") in ("cancelling", "cancelled"))


def wait_job_cancel(job_id: str, timeout: float) -> bool:
    """Wait up to timeout seconds. Return True if cancel was requested."""
    if timeout <= 0:
        return _cancel_event(job_id).is_set()
    return _cancel_event(job_id).wait(timeout)


class JobWorker:
    def __init__(self, poll_seconds: float = 1.0):
        self.poll_seconds = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.recover_stale_cancelling()
        self._thread = threading.Thread(target=self._loop, name="si-job-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def recover_stale_cancelling(self) -> int:
        ensure_data_dirs()
        conn = connect(get_db_path())
        try:
            repo = Repository(conn)
            return repo.finalize_stale_cancelling()
        finally:
            conn.close()

    def _loop(self) -> None:
        ensure_data_dirs()
        while not self._stop.is_set():
            try:
                self.process_one()
            except Exception:
                traceback.print_exc()
            self._stop.wait(self.poll_seconds)

    def process_one(self) -> bool:
        ensure_data_dirs()
        conn = connect(get_db_path())
        repo = Repository(conn)
        job = repo.claim_next_job()
        if not job:
            conn.close()
            return False
        try:
            self._run_job(repo, job)
        except Exception as e:
            if job_cancel_requested(repo, job["id"]):
                self._finalize_cancelled(repo, job)
            else:
                repo.update_job(
                    job["id"],
                    status="失败",
                    reason=str(e)[:500],
                    finished=True,
                    products_seen=0,
                    variants_seen=0,
                )
            traceback.print_exc()
        finally:
            clear_job_cancel(job["id"])
            try:
                purge_raw(get_raw_dir(), older_than_days=60)
            except Exception:
                pass
            conn.close()
        return True

    def _finalize_cancelled(self, repo: Repository, job: dict, *, products_seen: int = 0, variants_seen: int = 0) -> None:
        job_id = job["id"]
        runs = repo.list_job_site_runs(job_id)
        seen_ok_or_fail = {r["site_id"] for r in runs if r.get("status") in ("ok", "failed", "skipped", "deferred")}
        scope = json.loads(job.get("scope_json") or "{}")
        site_ids = list(scope.get("site_ids") or [])
        for run in runs:
            if run.get("status") == "running":
                repo.upsert_job_site_run(
                    job_id=job_id,
                    site_id=run["site_id"],
                    status="skipped",
                    error_message="已取消",
                    finished_at=_utc_now(),
                )
                seen_ok_or_fail.add(run["site_id"])
        for site_id in site_ids:
            if site_id in seen_ok_or_fail:
                continue
            repo.upsert_job_site_run(
                job_id=job_id,
                site_id=site_id,
                status="skipped",
                error_message="已取消",
                finished_at=_utc_now(),
            )
        repo.update_job(
            job_id,
            status="cancelled",
            reason="用户取消",
            finished=True,
            products_seen=products_seen,
            variants_seen=variants_seen,
        )

    def _run_job(self, repo: Repository, job: dict) -> None:
        data_type = job["data_type"]
        scope = json.loads(job.get("scope_json") or "{}")
        project_id = job.get("project_id")
        if job_cancel_requested(repo, job["id"]):
            self._finalize_cancelled(repo, job)
            return
        if data_type == "seo":
            if job_cancel_requested(repo, job["id"]):
                self._finalize_cancelled(repo, job)
                return
            repo.update_job(
                job["id"],
                status="未执行",
                reason="SEO 一期占位，不采集",
                finished=True,
                products_seen=0,
                variants_seen=0,
            )
            return
        if data_type == "probe":
            self._run_probe_job(repo, job, scope, project_id)
            return

        settings = repo.get_collect_settings()
        profile = get_profile(settings.get("profile"))
        collector = get_collector(data_type, profile=profile.name)
        site_ids = scope.get("site_ids") or []
        if not site_ids and project_id:
            site_ids = [s["id"] for s in repo.list_sites(project_id) if s.get("enabled")]
        site_ids = interleave_site_ids(repo, site_ids)

        bday = scope.get("business_date") or business_date_today()
        errors: list[str] = []
        facts_written = 0
        products_seen: set[str] = set()
        variants_seen: set[str] = set()
        deferred: dict[str, dict] = {}
        retries_used: dict[str, int] = {}
        streak_hosts: list[str] = []
        cancelled = False

        def mark_run(site_id: str, **kwargs) -> None:
            repo.upsert_job_site_run(job_id=job["id"], site_id=site_id, **kwargs)

        def collect_site(site_id: str, *, allow_defer: bool) -> str:
            nonlocal facts_written, cancelled
            started = time.monotonic()
            started_at = _utc_now()
            if job_cancel_requested(repo, job["id"]):
                cancelled = True
                mark_run(
                    site_id,
                    status="skipped",
                    error_message="已取消",
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    pages_fetched=0,
                    variants_seen=0,
                )
                return "cancelled"
            site = repo.get_site(site_id)
            if not site:
                errors.append(f"site {site_id} missing")
                mark_run(
                    site_id,
                    status="failed",
                    error_message="site missing",
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    pages_fetched=0,
                    variants_seen=0,
                )
                return "failed"
            if site.get("probe_status") != "pass" or not site.get("enabled"):
                msg = (
                    f"site {site_id} blocked: probe_status={site.get('probe_status')} enabled={site.get('enabled')}"
                )
                errors.append(msg)
                mark_run(
                    site_id,
                    status="skipped",
                    error_message=msg,
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                    pages_fetched=0,
                    variants_seen=0,
                )
                return "skipped"

            mark_run(site_id, status="running", started_at=started_at, error_message=None)
            raw_dir = get_raw_dir() / project_id / site_id / bday
            raw_dir.mkdir(parents=True, exist_ok=True)
            cjob = CollectJob(
                job_id=job["id"],
                project_id=project_id,
                site_id=site_id,
                base_url=site["base_url"],
                mode=site.get("collect_mode") or "products.json",
                data_type=data_type,
                business_date=bday,
                raw_dir=raw_dir,
                currency_hint=site.get("currency"),
            )
            wrote = 0
            pages = 0
            site_variants: set[str] = set()
            err_msg = None
            http_status = None
            retry_after = None
            hit_429 = False
            for batch in collector.iter_pages(cjob):
                if job_cancel_requested(repo, job["id"]):
                    cancelled = True
                    duration_ms = int((time.monotonic() - started) * 1000)
                    mark_run(
                        site_id,
                        status="skipped",
                        pages_fetched=pages,
                        variants_seen=len(site_variants),
                        error_message="已取消",
                        started_at=started_at,
                        finished_at=_utc_now(),
                        duration_ms=duration_ms,
                    )
                    return "cancelled"
                if batch.error_message:
                    err_msg = batch.error_message
                    http_status = batch.http_status
                    retry_after = batch.retry_after_s
                    hit_429 = _is_429(batch)
                    errors.append(f"{site_id} page {batch.page}: {batch.error_message}")
                    break
                pages += 1
                if batch.facts:
                    repo.apply_page_batch(
                        project_id=project_id,
                        site_id=site_id,
                        business_date=bday,
                        batch=batch,
                    )
                    wrote += len(batch.facts)
                    facts_written += len(batch.facts)
                    for fact in batch.facts:
                        if getattr(fact, "handle", None):
                            products_seen.add(f"{site_id}:{fact.handle}")
                        vid = getattr(fact, "variant_id", None)
                        if vid is not None:
                            key = f"{site_id}:{vid}"
                            variants_seen.add(key)
                            site_variants.add(key)
            duration_ms = int((time.monotonic() - started) * 1000)
            finished_at = _utc_now()
            if hit_429 and allow_defer:
                wait_s = retry_after if retry_after is not None else profile.default_retry_after
                wait_s = min(float(wait_s), profile.retry_after_cap)
                deferred[site_id] = {
                    "retry_at": time.time() + wait_s,
                    "retry_after_s": wait_s,
                    "host": host_from_url(site.get("base_url")),
                }
                mark_run(
                    site_id,
                    status="deferred",
                    pages_fetched=pages,
                    variants_seen=len(site_variants),
                    http_status=http_status or 429,
                    error_message=err_msg,
                    retry_after_s=wait_s,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                )
                return "deferred"
            if err_msg or (wrote == 0 and pages == 0):
                if wrote == 0 and not err_msg:
                    err_msg = f"site {site_id} produced no facts"
                    errors.append(err_msg)
                mark_run(
                    site_id,
                    status="failed",
                    pages_fetched=pages,
                    variants_seen=len(site_variants),
                    http_status=http_status,
                    error_message=err_msg,
                    retry_after_s=retry_after,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=duration_ms,
                )
                return "failed"
            mark_run(
                site_id,
                status="ok",
                pages_fetched=pages,
                variants_seen=len(site_variants),
                http_status=200,
                error_message=None,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
            )
            return "ok"

        def note_429_host(host: str) -> None:
            nonlocal cancelled
            if host and host not in streak_hosts:
                streak_hosts.append(host)
            if len(streak_hosts) >= profile.cross_host_429_threshold:
                repo.update_job_progress(
                    job["id"],
                    {"cooling": True, "message": "冷却中", "hosts": list(streak_hosts)},
                )
                if wait_job_cancel(job["id"], float(profile.global_cooldown_s)) or job_cancel_requested(repo, job["id"]):
                    cancelled = True
                    return
                streak_hosts.clear()
                repo.update_job_progress(job["id"], {"cooling": False})

        for site_id in site_ids:
            if job_cancel_requested(repo, job["id"]):
                cancelled = True
                break
            result = collect_site(site_id, allow_defer=True)
            if result == "cancelled":
                cancelled = True
                break
            if result == "deferred":
                note_429_host(deferred[site_id].get("host") or "")
                if cancelled:
                    break
            elif result == "ok":
                streak_hosts.clear()

        remaining_retries = profile.max_site_retries
        while (not cancelled) and deferred and remaining_retries > 0:
            remaining_retries -= 1
            pending = list(deferred.items())
            future = [info["retry_at"] for _, info in pending if info["retry_at"] > time.time()]
            if future:
                wait_s = max(0.0, min(future) - time.time())
                if wait_s:
                    if wait_job_cancel(job["id"], wait_s) or job_cancel_requested(repo, job["id"]):
                        cancelled = True
                        break
            ready_ids = [sid for sid, info in pending if info["retry_at"] <= time.time() + 0.05]
            if not ready_ids:
                ready_ids = [sid for sid, _ in pending]
            for site_id in ready_ids:
                if job_cancel_requested(repo, job["id"]):
                    cancelled = True
                    break
                retries_used[site_id] = retries_used.get(site_id, 0) + 1
                deferred.pop(site_id, None)
                allow_defer = remaining_retries > 0
                result = collect_site(site_id, allow_defer=allow_defer)
                if result == "cancelled":
                    cancelled = True
                    break
                if result == "deferred":
                    note_429_host((deferred.get(site_id) or {}).get("host") or "")
                    if cancelled:
                        break
                elif result == "ok":
                    streak_hosts.clear()

        if cancelled or job_cancel_requested(repo, job["id"]):
            self._finalize_cancelled(
                repo,
                job,
                products_seen=int(len(products_seen)),
                variants_seen=int(len(variants_seen)),
            )
            return

        for site_id, info in list(deferred.items()):
            mark_run(
                site_id,
                status="failed",
                error_message="429 retries exhausted",
                retry_after_s=info.get("retry_after_s"),
                finished_at=_utc_now(),
            )
            deferred.pop(site_id, None)

        runs = repo.list_job_site_runs(job["id"])
        ok_n = sum(1 for r in runs if r.get("status") == "ok")
        fail_n = sum(1 for r in runs if r.get("status") in ("failed", "skipped", "deferred"))
        seen_kwargs = {
            "products_seen": int(len(products_seen)),
            "variants_seen": int(len(variants_seen)),
        }
        target_n = len(site_ids)
        if target_n == 0:
            status = "失败"
        elif fail_n == 0 and ok_n == target_n and len(variants_seen) > 0:
            status = "成功"
        elif facts_written > 0 or ok_n > 0:
            status = "partial"
        else:
            status = "失败"
            if not errors:
                errors.append("no variants collected")
        repo.update_job(
            job["id"],
            status=status,
            reason="; ".join(errors)[:800] if errors and status != "成功" else None,
            finished=True,
            **seen_kwargs,
        )

    def _run_probe_job(self, repo: Repository, job: dict, scope: dict, project_id: str | None) -> None:
        site_ids = scope.get("site_ids") or []
        if not site_ids and project_id:
            site_ids = [s["id"] for s in repo.list_sites(project_id)]
        site_ids = interleave_site_ids(repo, site_ids)
        total = len(site_ids)
        done = 0
        passed = 0
        failed = 0
        pending = 0
        errors: list[str] = []
        for site_id in site_ids:
            if job_cancel_requested(repo, job["id"]):
                self._finalize_cancelled(repo, job, products_seen=int(done), variants_seen=int(passed))
                return
            started = time.monotonic()
            started_at = _utc_now()
            site = repo.get_site(site_id)
            if not site:
                errors.append(f"site {site_id} missing")
                failed += 1
                done += 1
                repo.upsert_job_site_run(
                    job_id=job["id"],
                    site_id=site_id,
                    status="failed",
                    error_message="site missing",
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
                repo.update_job_progress(
                    job["id"],
                    {"total": total, "done": done, "pass": passed, "fail": failed, "pending": pending},
                )
                continue
            try:
                result = probe_shopify_ratio(site["base_url"], currency_hint=site.get("currency"))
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
                run_status = "ok" if result.status == "pass" else ("failed" if result.status == "fail" else "ok")
                if result.status == "pass":
                    passed += 1
                elif result.status == "pending":
                    pending += 1
                    run_status = "ok"
                else:
                    failed += 1
                    run_status = "failed"
                repo.upsert_job_site_run(
                    job_id=job["id"],
                    site_id=site_id,
                    status=run_status,
                    error_message=result.reason,
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            except Exception as e:
                errors.append(f"{site_id}: {e}")
                failed += 1
                repo.upsert_job_site_run(
                    job_id=job["id"],
                    site_id=site_id,
                    status="failed",
                    error_message=str(e)[:300],
                    started_at=started_at,
                    finished_at=_utc_now(),
                    duration_ms=int((time.monotonic() - started) * 1000),
                )
            done += 1
            repo.update_job_progress(
                job["id"],
                {"total": total, "done": done, "pass": passed, "fail": failed, "pending": pending},
            )
        if job_cancel_requested(repo, job["id"]):
            self._finalize_cancelled(repo, job, products_seen=int(done), variants_seen=int(passed))
            return
        status = "成功" if not errors and failed == 0 else ("partial" if passed > 0 or pending > 0 else "失败")
        repo.update_job(
            job["id"],
            status=status,
            reason="; ".join(errors)[:800] if errors else None,
            finished=True,
            products_seen=int(done),
            variants_seen=int(passed),
        )


worker = JobWorker()


def run_worker_forever() -> None:
    worker.start()
    while True:
        time.sleep(3600)
