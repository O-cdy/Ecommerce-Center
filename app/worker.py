from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from app.paths import get_db_path, get_raw_dir, ensure_data_dirs
from app.site_order import interleave_by_brand, interleave_site_ids
from collectors.price.probe import probe_shopify_ratio
from collectors.registry import get_collector
from models import CollectJob
from storage.db import connect, init_db
from storage.raw_store import purge_raw
from storage.repository import Repository

SHANGHAI = ZoneInfo("Asia/Shanghai")


def business_date_today() -> str:
    return datetime.now(SHANGHAI).date().isoformat()


class JobWorker:
    def __init__(self, poll_seconds: float = 1.0):
        self.poll_seconds = poll_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="si-job-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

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
        init_db(conn)
        repo = Repository(conn)
        job = repo.claim_next_job()
        if not job:
            conn.close()
            return False
        try:
            self._run_job(repo, job)
        except Exception as e:
            repo.update_job(job["id"], status="失败", reason=str(e)[:500], finished=True)
            traceback.print_exc()
        finally:
            try:
                purge_raw(get_raw_dir(), older_than_days=60)
            except Exception:
                pass
            conn.close()
        return True

    def _run_job(self, repo: Repository, job: dict) -> None:
        data_type = job["data_type"]
        scope = json.loads(job.get("scope_json") or "{}")
        project_id = job.get("project_id")
        if data_type == "seo":
            repo.update_job(job["id"], status="未执行", reason="SEO 一期占位，不采集", finished=True)
            return
        if data_type == "probe":
            self._run_probe_job(repo, job, scope, project_id)
            return

        collector = get_collector(data_type)
        site_ids = scope.get("site_ids") or []
        if not site_ids and project_id:
            site_ids = [s["id"] for s in repo.list_sites(project_id) if s.get("enabled")]
        site_ids = interleave_site_ids(repo, site_ids)

        bday = scope.get("business_date") or business_date_today()
        errors: list[str] = []
        facts_written = 0
        products_seen: set[str] = set()
        variants_seen: set[str] = set()
        for site_id in site_ids:
            site = repo.get_site(site_id)
            if not site:
                errors.append(f"site {site_id} missing")
                continue
            if site.get("probe_status") != "pass" or not site.get("enabled"):
                errors.append(
                    f"site {site_id} blocked: probe_status={site.get('probe_status')} enabled={site.get('enabled')}"
                )
                continue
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
            for batch in collector.iter_pages(cjob):
                if batch.error_message:
                    errors.append(f"{site_id} page {batch.page}: {batch.error_message}")
                    break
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
                            variants_seen.add(f"{site_id}:{vid}")
            if wrote == 0 and not any(site_id in e for e in errors):
                errors.append(f"site {site_id} produced no facts")

        seen_kwargs = {
            "products_seen": len(products_seen),
            "variants_seen": len(variants_seen),
        }
        if errors:
            status = "partial" if facts_written > 0 else "失败"
            repo.update_job(
                job["id"],
                status=status,
                reason="; ".join(errors)[:800],
                finished=True,
                **seen_kwargs,
            )
        else:
            repo.update_job(job["id"], status="成功", reason=None, finished=True, **seen_kwargs)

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
            site = repo.get_site(site_id)
            if not site:
                errors.append(f"site {site_id} missing")
                failed += 1
                done += 1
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
                if result.status == "pass":
                    passed += 1
                elif result.status == "pending":
                    pending += 1
                else:
                    failed += 1
            except Exception as e:
                errors.append(f"{site_id}: {e}")
                failed += 1
            done += 1
            repo.update_job_progress(
                job["id"],
                {"total": total, "done": done, "pass": passed, "fail": failed, "pending": pending},
            )
        status = "成功" if not errors and failed == 0 else ("partial" if passed > 0 or pending > 0 else "失败")
        repo.update_job(
            job["id"],
            status=status,
            reason="; ".join(errors)[:800] if errors else None,
            finished=True,
            products_seen=done,
            variants_seen=passed,
        )


worker = JobWorker()


def run_worker_forever() -> None:
    worker.start()
    while True:
        time.sleep(3600)
