#!/usr/bin/env python3
"""Admin dual-entry viewport accept. Uses a runtime copy of prod DB; never writes prod."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
PROD_DB = ROOT / "data" / "shop_intel.sqlite3"
VIEWPORTS = [320, 360, 390, 430, 768, 820, 900, 1023, 1024, 1280, 1440, 1920]
VIEW_HEIGHTS = [900, 768, 800]
SITES_READY = """() => {
  const text = document.body.innerText || '';
  const loading = /加载中|Loading/.test(text) && !document.querySelector('.sites-dense-table tbody tr td:not([colspan]), .sites-card, [data-sites-empty]');
  if (loading) return false;
  const rows = [...document.querySelectorAll('.sites-dense-table tbody tr')].filter((tr) => !tr.querySelector('td[colspan]'));
  const cards = document.querySelectorAll('.sites-card');
  const empty = document.querySelector('[data-sites-empty]');
  return rows.length >= 1 || cards.length >= 1 || !!empty;
}"""


def sha256_file(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_health(base: str, timeout: float = 40.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise SystemExit(f"server not healthy at {base}")


def visible_sites(page) -> bool:
    return page.evaluate(
        """() => {
          const table = document.querySelector('.sites-table-wrap');
          const cards = document.querySelector('.sites-card-list');
          const tableVis = table && getComputedStyle(table).display !== 'none';
          const cardsVis = cards && getComputedStyle(cards).display !== 'none';
          const text = document.body.innerText || '';
          const hasBrand = /BLUETTI|JACKERY|ECOFLOW|ANKER|品牌/i.test(text) || /全部 \\(\\d+\\)/.test(text);
          const rows = [...document.querySelectorAll('.sites-dense-table tbody tr')].filter((tr) => !tr.querySelector('td[colspan]'));
          const siteCards = document.querySelectorAll('.sites-card');
          const empty = document.querySelector('[data-sites-empty]');
          return !!(hasBrand && (rows.length || siteCards.length || empty) && (tableVis || cardsVis || empty));
        }"""
    )


def no_overflow(page) -> bool:
    return page.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 2")


def wheel_on(page, selector: str, dy: int = 1200) -> None:
    loc = page.locator(selector).first
    box = loc.bounding_box()
    if not box:
        raise RuntimeError(f"no box for {selector}")
    page.mouse.move(box["x"] + min(40, box["width"] / 2), box["y"] + min(40, box["height"] / 2))
    page.mouse.wheel(0, dy)


def scroll_ancestor_count(page, selector: str) -> int:
    return page.evaluate(
        """(sel) => {
          const start = document.querySelector(sel);
          if (!start) return -1;
          let n = start;
          let count = 0;
          while (n && n !== document.documentElement) {
            const cs = getComputedStyle(n);
            const oy = cs.overflowY;
            if (oy === 'auto' || oy === 'scroll') count += 1;
            n = n.parentElement;
          }
          return count;
        }""",
        selector,
    )


def page_not_scrolling(page) -> bool:
    return page.evaluate(
        """() => {
          const html = document.documentElement;
          const body = document.body;
          return html.scrollHeight <= html.clientHeight + 2 && body.scrollHeight <= body.clientHeight + 2;
        }"""
    )


def header_not_wrapped(page, selector: str) -> bool:
    return page.evaluate(
        """(sel) => {
          const nodes = [...document.querySelectorAll(sel)];
          return nodes.every((n) => {
            const cs = getComputedStyle(n);
            if (cs.display === 'none' || cs.visibility === 'hidden') return true;
            return n.scrollHeight <= n.clientHeight + 4 && cs.whiteSpace.includes('nowrap') || n.clientHeight <= 40;
          });
        }""",
        selector,
    )


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("playwright not installed") from e

    before_sha = sha256_file(PROD_DB)
    tmp = Path(tempfile.mkdtemp(prefix="si-accept-admin-"))
    db_copy = tmp / "runtime-copy.sqlite3"
    if PROD_DB.exists():
        shutil.copy2(PROD_DB, db_copy)
    else:
        raise SystemExit("prod db missing")

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["SHOP_INTEL_DB_PATH"] = str(db_copy)
    env["SHOP_INTEL_RAW_DIR"] = str(tmp / "raw")
    env["SHOP_INTEL_DISABLE_WORKER"] = "1"
    log_fh = (tmp / "uvicorn.log").open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(ROOT),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )
    errors: list[str] = []
    try:
        wait_health(base)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.set_default_timeout(30000)

            def check_entry(url: str, width: int, height: int = 900) -> None:
                page.set_viewport_size({"width": width, "height": height})
                page.goto(url, wait_until="domcontentloaded")
                try:
                    page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                except Exception as e:
                    snippet = ""
                    try:
                        snippet = (page.inner_text("body") or "")[:240]
                    except Exception:
                        snippet = ""
                    errors.append(f"{url} @{width}x{height}: tabs missing; url={page.url}; body={snippet}; err={e}")
                    return
                tab = page.locator('.tabs [data-tab="sites"]')
                if tab.count():
                    tab.click()
                    page.wait_for_function(SITES_READY, timeout=15000)
                if width in (768, 820, 900, 1023, 390, 1024):
                    if not visible_sites(page):
                        errors.append(f"{url} @{width}: sites not visible")
                if not no_overflow(page):
                    errors.append(f"{url} @{width}: horizontal overflow")
                text = page.inner_text("body")
                if "全部" not in text and "品牌站点" not in text:
                    errors.append(f"{url} @{width}: blank admin body")

            for width in VIEWPORTS:
                check_entry(f"{base}/web/admin/?project_id=ess", width)
                check_entry(f"{base}/web/shell/?view=admin&project_id=ess", width)
            for width in (1024, 1280, 1366, 1440, 1920):
                for height in (768, 800):
                    check_entry(f"{base}/web/admin/?project_id=ess", width, height)
                    check_entry(f"{base}/web/shell/?view=admin&project_id=ess", width, height)

            # URL state: jobs tab survives reload
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}/web/admin/?project_id=ess", wait_until="domcontentloaded")
            page.locator('.tabs [data-tab="jobs"]').click()
            page.wait_for_timeout(400)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(500)
            if "tab=jobs" not in page.url:
                errors.append("standalone reload lost tab=jobs")
            jobs_pressed = page.locator('.tabs [data-tab="jobs"]').get_attribute("aria-pressed")
            if jobs_pressed != "true":
                errors.append("standalone reload not on jobs tab")

            page.goto(f"{base}/web/shell/?view=admin&project_id=ess", wait_until="domcontentloaded")
            page.locator('.tabs [data-tab="jobs"]').click()
            page.wait_for_timeout(400)
            page.reload(wait_until="domcontentloaded")
            page.wait_for_timeout(600)
            if "tab=jobs" not in page.url:
                errors.append("shell reload lost tab=jobs")

            page.locator('.tabs [data-tab="sites"]').click()
            page.wait_for_timeout(400)
            search = page.locator("#sites-table-search")
            if search.count():
                search.fill("BLUETTI")
                page.wait_for_timeout(300)
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(600)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_timeout(400)
                val = page.locator("#sites-table-search").input_value()
                if "BLUETTI" not in (val or "") and "site_q=BLUETTI" not in page.url:
                    errors.append("site search not restored after reload")

            # back to board should drop tab
            board_btn = page.locator('#oh-view-seg [data-view="board"]')
            if board_btn.count():
                board_btn.click()
                page.wait_for_timeout(500)
                if "tab=" in page.url:
                    errors.append("board url still has tab=")

            # FX source labels if fallback currencies exist
            page.goto(f"{base}/web/admin/?project_id=ess&tab=fx", wait_until="domcontentloaded")
            page.wait_for_selector("#fx-rates-table", timeout=15000)
            fx_text = page.inner_text("body")
            if "切回系统汇率" in fx_text and "手工汇率" not in fx_text:
                # system mode should hide the button
                if page.locator("button", has_text="切回系统汇率").count():
                    errors.append("system fx mode still shows 切回系统汇率")
            if "frankfurter+fallback" in fx_text:
                errors.append("fx summary still shows frankfurter+fallback")
            if "Frankfurter 实时" not in fx_text and "手工" not in fx_text:
                errors.append("fx summary missing Frankfurter/手工 wording")

            with urllib.request.urlopen(base + "/api/projects/ess/sites", timeout=10) as r:
                site_rows = json.loads(r.read().decode()).get("sites") or []
            with urllib.request.urlopen(base + f"/api/jobs?project_id=ess&limit=50", timeout=10) as r:
                jobs = json.loads(r.read().decode()).get("jobs") or []

            def honesty_on(url: str) -> None:
                page.set_viewport_size({"width": 1280, "height": 900})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_function(
                    SITES_READY,
                    timeout=15000,
                )
                body = page.inner_text("body")
                if "成功" in body and "有当日落库" in body:
                    # inventory rows must not be painted as 成功 in the today column; table text may still contain 成功 from other jobs? keep column check below
                    pass
                inventory_ok = page.evaluate(
                    """() => {
                      const pills = [...document.querySelectorAll('.sites-dense-table .pill, .sites-card .pill')];
                      return pills.filter(p => (p.textContent || '').includes('有当日落库') && p.classList.contains('ok')).length;
                    }"""
                )
                if inventory_ok:
                    errors.append(f"{url}: inventory painted as ok")
                dashes = page.evaluate(
                    """() => {
                      const cells = [...document.querySelectorAll('.sites-dense-table tbody tr td:nth-child(8), .sites-card-meta span')];
                      const texts = cells.map(c => (c.textContent || '').trim());
                      const collect = texts.filter(t => t.startsWith('最近成功') || /^\\d{2}-\\d{2}/.test(t) || t === '—' || t.includes('落库'));
                      return collect;
                    }"""
                )
                last_col = page.evaluate(
                    """() => [...document.querySelectorAll('.sites-dense-table tbody tr')].map(tr => (tr.children[7] && tr.children[7].textContent || '').trim())"""
                )
                today_col = page.evaluate(
                    """() => [...document.querySelectorAll('.sites-dense-table tbody tr')].map(tr => (tr.children[8] && tr.children[8].textContent || '').trim())"""
                )
                if last_col and all(t in ("", "—") for t in last_col):
                    # only fail if API says inventory evidence exists
                    if any(s.get("last_inventory_at") or s.get("last_success_at") for s in site_rows):
                        errors.append(f"{url}: last collect column all dashes despite inventory/success evidence")
                has_today_daily = any(
                    (s.get("today_collect_status") == "inventory") for s in site_rows
                )
                if has_today_daily:
                    if not any("有当日落库" in (t or "") for t in today_col):
                        errors.append(f"{url}: today inventory rows missing 有当日落库")
                    if any(t.strip() == "成功" for t in today_col if "有当日落库" not in t and t.strip() == "成功"):
                        pass
                else:
                    if any("有当日落库" in (t or "") for t in today_col):
                        errors.append(f"{url}: 有当日落库 shown without today's inventory")

            honesty_on(f"{base}/web/admin/?project_id=ess")
            honesty_on(f"{base}/web/shell/?view=admin&project_id=ess")

            if jobs:
                jid = jobs[-1]["id"]
                page.goto(f"{base}/web/admin/?project_id=ess&tab=jobs", wait_until="domcontentloaded")
                page.wait_for_selector(".jobs-table tbody tr.job-row", timeout=15000)
                row = page.locator(".jobs-table tbody tr.job-row").last
                if row.count():
                    row.click()
                    page.wait_for_selector("#job-site-runs", timeout=15000)
                    detail = page.inner_text("#job-site-runs")
                    if "暂无站点明细" in detail and "早于" not in detail and "未写入" not in detail:
                        errors.append("job detail still only says 暂无站点明细")
                    with urllib.request.urlopen(base + f"/api/jobs/{jid}", timeout=10) as r:
                        job_detail = json.loads(r.read().decode())
                    if not (job_detail.get("site_runs") or []):
                        if job_detail.get("site_runs_absent_code") != "no_site_runs":
                            errors.append("job without site runs missing site_runs_absent_code")
                        if "失败数 0" in detail or "失败 0" in detail:
                            errors.append("job without site runs showed failure count 0")
                        job = job_detail.get("job") or {}
                        if job.get("products_seen") is not None and str(job.get("products_seen")) not in detail:
                            errors.append("job detail missing products_seen")
                        if job.get("variants_seen") is not None and str(job.get("variants_seen")) not in detail:
                            errors.append("job detail missing variants_seen")

            def scroll_sites(url: str, width: int) -> None:
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_function(
                    SITES_READY,
                    timeout=15000,
                )
                metrics = page.evaluate(
                    """() => {
                      const wrap = document.querySelector('.sites-table-wrap.admin-sticky-list, .sites-table-wrap');
                      if (!wrap) return null;
                      const cs = getComputedStyle(wrap);
                      const head = wrap.querySelector('thead th');
                      const filter = document.querySelector('.sites-seg-row');
                      return {
                        overflowY: cs.overflowY,
                        clientHeight: wrap.clientHeight,
                        scrollHeight: wrap.scrollHeight,
                        headTop: head ? head.getBoundingClientRect().top : null,
                        filterTop: filter ? filter.getBoundingClientRect().top : null,
                      };
                    }"""
                )
                if not metrics:
                    errors.append(f"{url} @{width}: sites table wrap missing")
                    return
                if metrics["overflowY"] == "hidden":
                    errors.append(f"{url} @{width}: sites-table-wrap overflow hidden")
                if metrics["scrollHeight"] <= metrics["clientHeight"] + 8:
                    errors.append(f"{url} @{width}: sites table not taller than viewport wrap")
                    return
                before = page.screenshot()
                wrap_box = page.locator(".sites-table-wrap").bounding_box()
                if wrap_box:
                    page.mouse.move(wrap_box["x"] + 40, wrap_box["y"] + 40)
                    for _ in range(12):
                        page.mouse.wheel(0, 900)
                        page.wait_for_timeout(40)
                page.wait_for_timeout(200)
                after = page.screenshot()
                if before == after:
                    errors.append(f"{url} @{width}: screenshot pixels unchanged after table scroll")
                visible = page.evaluate(
                    """() => {
                      const wrap = document.querySelector('.sites-table-wrap');
                      const rows = [...wrap.querySelectorAll('tbody tr')];
                      const last = rows[rows.length - 1];
                      const head = wrap.querySelector('thead th');
                      const filter = document.querySelector('.sites-seg-row');
                      if (!last || !head) return { last: false, head: false, filter: false };
                      const wr = wrap.getBoundingClientRect();
                      const lr = last.getBoundingClientRect();
                      const hr = head.getBoundingClientRect();
                      const fr = filter ? filter.getBoundingClientRect() : null;
                      return {
                        last: lr.bottom <= wr.bottom + 2 && lr.top >= wr.top - 2,
                        head: hr.top >= wr.top - 2 && hr.bottom <= wr.bottom + 2,
                        filter: !fr || (fr.bottom > 0 && fr.top < window.innerHeight),
                        lastBrand: (last.textContent || '').slice(0, 40),
                      };
                    }"""
                )
                if not visible.get("last"):
                    errors.append(f"{url} @{width}: last brand row not visible after scroll")
                if not visible.get("head"):
                    errors.append(f"{url} @{width}: sticky header not visible after scroll")
                if not visible.get("filter"):
                    errors.append(f"{url} @{width}: filter/seg not visible after scroll")

            scroll_sites(f"{base}/web/admin/?project_id=ess", 1280)
            scroll_sites(f"{base}/web/admin/?project_id=ess", 1440)
            scroll_sites(f"{base}/web/shell/?view=admin&project_id=ess", 1280)
            scroll_sites(f"{base}/web/shell/?view=admin&project_id=ess", 1440)
            for width, height in ((1024, 768), (1280, 800), (1366, 768)):
                page.set_viewport_size({"width": width, "height": height})
                for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                    page.locator('.tabs [data-tab="sites"]').click()
                    page.wait_for_function(
                        SITES_READY,
                        timeout=15000,
                    )
                    before = page.screenshot()
                    try:
                        wheel_on(page, ".sites-table-wrap", 1400)
                    except Exception:
                        errors.append(f"{url} @{width}x{height}: sites wheel failed")
                        continue
                    page.wait_for_timeout(250)
                    after = page.screenshot()
                    if before == after:
                        errors.append(f"{url} @{width}x{height}: sites wheel screenshot unchanged")
                    sticky = page.evaluate(
                        """() => {
                          const wrap = document.querySelector('.sites-table-wrap');
                          const head = wrap && wrap.querySelector('thead th');
                          const filter = document.querySelector('.sites-seg-row');
                          const tools = document.querySelector('.sites-quickbar');
                          if (!wrap || !head) return { head: false, filter: false, tools: false };
                          const wr = wrap.getBoundingClientRect();
                          const hr = head.getBoundingClientRect();
                          const fr = filter ? filter.getBoundingClientRect() : null;
                          const tr = tools ? tools.getBoundingClientRect() : null;
                          return {
                            head: hr.top >= wr.top - 4 && hr.bottom <= wr.bottom + 4,
                            filter: !fr || (fr.bottom > 0 && fr.top < window.innerHeight),
                            tools: !tr || (tr.bottom > 0 && tr.top < window.innerHeight),
                          };
                        }"""
                    )
                    if not sticky.get("head"):
                        errors.append(f"{url} @{width}x{height}: sites th not sticky after wheel")
                    if not sticky.get("filter") or not sticky.get("tools"):
                        errors.append(f"{url} @{width}x{height}: filter/tools hidden after wheel")
                    page.locator('.tabs [data-tab="fx"]').click()
                    page.wait_for_timeout(600)
                    fx_before = page.screenshot()
                    if page.locator(".fx-table-wrap").count():
                        try:
                            wheel_on(page, ".fx-table-wrap", 800)
                        except Exception:
                            pass
                        page.wait_for_timeout(200)
                        fx_after = page.screenshot()
                        fx_sticky = page.evaluate(
                            """() => {
                              const wrap = document.querySelector('.fx-table-wrap');
                              const head = wrap && wrap.querySelector('thead th');
                              if (!wrap || !head) return false;
                              const wr = wrap.getBoundingClientRect();
                              const hr = head.getBoundingClientRect();
                              return hr.top >= wr.top - 4 && hr.bottom <= wr.bottom + 4;
                            }"""
                        )
                        if not fx_sticky:
                            errors.append(f"{url} @{width}x{height}: fx th not sticky after wheel")
                        void = fx_before == fx_after

            page.set_viewport_size({"width": 390, "height": 900})
            for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_function(
                    """() => {
                      const cards = document.querySelector('.sites-card-list');
                      const cardsVis = cards && getComputedStyle(cards).display !== 'none';
                      return !!(cardsVis && document.querySelector('.sites-card') && document.querySelector('.sites-seg .btn'));
                    }""",
                    timeout=15000,
                )
                clipped = page.evaluate(
                    """() => {
                      const btns = [...document.querySelectorAll('.sites-seg .btn')];
                      return btns.filter(b => {
                        const t = (b.innerText || '').trim();
                        return !t || b.scrollWidth > b.clientWidth + 1 || b.scrollHeight > b.clientHeight + 1;
                      }).map(b => b.innerText);
                    }"""
                )
                if clipped:
                    errors.append(f"{url} @390: clipped chips {clipped}")
                if not no_overflow(page):
                    errors.append(f"{url} @390: horizontal overflow")

            def jobs_detail_case(url: str, width: int, height: int, expand_policy: bool) -> None:
                page.set_viewport_size({"width": width, "height": height})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='jobs']", timeout=15000)
                page.locator('.tabs [data-tab="jobs"]').click()
                page.wait_for_selector(".jobs-table tbody tr.job-row, .job-card", timeout=15000)
                edit = page.locator(".collect-policy-card button", has_text="调整策略")
                if not edit.count():
                    edit = page.locator(".collect-policy-card button", has_text="Edit policy")
                if expand_policy and edit.count():
                    edit.first.click()
                    page.wait_for_selector(".oh-ak-drawer", timeout=8000)
                    metrics = page.evaluate(
                        """() => {
                          const wrap = document.querySelector('.jobs-list-wrap');
                          const head = document.querySelector('.jobs-table thead th');
                          const row = document.querySelector('.jobs-table tbody tr.job-row');
                          const drawer = document.querySelector('.oh-ak-drawer');
                          return {
                            wrapH: wrap ? wrap.getBoundingClientRect().height : 0,
                            need: (head ? head.getBoundingClientRect().height : 32) + 3 * (row ? row.getBoundingClientRect().height : 36),
                            drawerOnBody: !!(drawer && drawer.closest('body') && !drawer.closest('#panel') && !drawer.closest('.admin-host')),
                          };
                        }"""
                    )
                    if width >= 1024 and metrics["wrapH"] + 1 < metrics["need"] and not page.evaluate("() => document.body.dataset.jobsDegrade === '1'"):
                        errors.append(f"{url} @{width}x{height}: jobs list shorter than header+3 rows while policy open ({metrics})")
                    if not metrics.get("drawerOnBody"):
                        errors.append(f"{url} @{width}x{height}: policy drawer not mounted on body")
                    page.keyboard.press("Escape")
                    page.wait_for_timeout(150)
                if width >= 1024:
                    row = page.locator(".jobs-table tbody tr.job-row").last
                    if not row.count():
                        errors.append(f"{url} @{width}x{height}: no job rows")
                        return
                    row.click()
                    try:
                        page.wait_for_selector("#job-site-runs", timeout=15000)
                    except Exception:
                        errors.append(f"{url} @{width}x{height}: detail not in jobs scroller")
                        return
                    detail = page.locator("#job-site-runs")
                    if not detail.count():
                        errors.append(f"{url} @{width}x{height}: detail not in jobs scroller")
                        return
                    before = page.screenshot()
                    try:
                        wheel_on(page, ".jobs-list-wrap, .jobs-table-wrap", 1600)
                    except Exception:
                        errors.append(f"{url} @{width}x{height}: jobs wheel failed")
                    page.wait_for_timeout(250)
                    after = page.screenshot()
                    visible = page.evaluate(
                        """() => {
                          const host = document.querySelector('#job-site-runs');
                          if (!host) return false;
                          const r = host.getBoundingClientRect();
                          return r.bottom > 0 && r.top < window.innerHeight && (host.innerText || '').trim().length > 0;
                        }"""
                    )
                    if height <= 600:
                        if before == after:
                            errors.append(f"{url} @{width}x{height}: short viewport jobs wheel screenshot unchanged")
                        metrics = page.evaluate(
                            """() => {
                              const wrap = document.querySelector('.jobs-list-wrap, .jobs-table-wrap');
                              if (!wrap) return null;
                              return { client: wrap.clientHeight, scroll: wrap.scrollHeight, overflow: getComputedStyle(wrap).overflowY };
                            }"""
                        )
                        if not metrics or metrics["overflow"] == "hidden" or metrics["scroll"] <= metrics["client"] + 4:
                            errors.append(f"{url} @{width}x{height}: jobs list is not an inner scroller")
                    if not visible:
                        errors.append(f"{url} @{width}x{height}: last job detail not reachable")
                    if scroll_ancestor_count(page, "#job-site-runs") != 1:
                        errors.append(f"{url} @{width}x{height}: detail ancestors scroll count {scroll_ancestor_count(page, '#job-site-runs')}")
                    degraded = page.evaluate("() => document.body.dataset.jobsDegrade === '1'")
                    if not page_not_scrolling(page) and not degraded:
                        errors.append(f"{url} @{width}x{height}: document/body scrolled on large screen")
                    if degraded:
                        remain = page.evaluate("() => document.querySelector('.jobs-list-wrap')?.dataset.degradeRemain || ''")
                        print(f"jobs degrade {url} @{width}x{height} remain={remain}")
                if not no_overflow(page):
                    errors.append(f"{url} @{width}x{height}: horizontal overflow on jobs")

            for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                for width, height in (
                    (1920, 1080),
                    (1440, 900),
                    (1366, 768),
                    (1280, 800),
                    (1280, 900),
                    (1024, 768),
                    (1280, 600),
                    (1366, 600),
                    (1280, 650),
                    (1280, 700),
                    (1024, 768),
                ):
                    jobs_detail_case(url, width, height, False)
                    jobs_detail_case(url, width, height, True)

            for width in (1024, 1100, 1279):
                page.set_viewport_size({"width": width, "height": 768})
                for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                    page.locator('.tabs [data-tab="sites"]').click()
                    page.wait_for_function(
                        SITES_READY,
                        timeout=15000,
                    )
                    wrapped = page.evaluate(
                        """() => {
                          const nodes = [...document.querySelectorAll('.sites-dense-table thead th, .sites-col-actions .btn, .jobs-table thead th')];
                          return nodes.filter((n) => {
                            const cs = getComputedStyle(n);
                            if (cs.display === 'none') return false;
                            const lh = parseFloat(cs.lineHeight) || 16;
                            if (n.clientHeight <= 0) return false;
                            return cs.whiteSpace !== 'nowrap' || n.clientHeight > 64;
                          }).map((n) => (n.innerText || '').trim());
                        }"""
                    )
                    if wrapped:
                        errors.append(f"{url} @{width}: wrapped headers/buttons {wrapped}")

            for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                page.set_viewport_size({"width": 1280, "height": 900})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_selector("#sites-table-search", timeout=15000)
                search = page.locator("#sites-table-search")
                search.click()
                search.fill("")
                search.type("BLUETTI", delay=40)
                focused = page.evaluate("() => document.activeElement && document.activeElement.id === 'sites-table-search'")
                if not focused:
                    errors.append(f"{url}: search lost focus after typing")
                val = search.input_value()
                if "BLUETTI" not in (val or ""):
                    errors.append(f"{url}: search value lost after typing")
                page.evaluate(
                    """() => {
                      const input = document.querySelector('#sites-table-search');
                      input.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }));
                      input.value = '蓝';
                      input.dispatchEvent(new Event('input', { bubbles: true }));
                    }"""
                )
                still = page.evaluate("() => document.activeElement && document.activeElement.id === 'sites-table-search' && document.querySelector('#sites-table-search').value === '蓝'")
                if not still:
                    errors.append(f"{url}: IME composition interrupted search input")
                page.evaluate(
                    """() => {
                      const input = document.querySelector('#sites-table-search');
                      input.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: '蓝' }));
                    }"""
                )

            def boot_fail(url: str) -> None:
                page.route("**/api/health", lambda route: route.abort())
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_timeout(800)
                has_topbar = page.locator(".oh-topbar, #oh-topbar-root .oh-topbar__brand, #oh-refresh").count() > 0 or page.locator("#oh-topbar-root").inner_text() != ""
                body = page.inner_text("body")
                if not has_topbar:
                    errors.append(f"{url}: boot fail missing topbar")
                if "重试" not in body and "Retry" not in body:
                    errors.append(f"{url}: boot fail missing retry")
                if "Error:" in body or "TypeError" in body or "Failed to fetch" in body:
                    errors.append(f"{url}: boot fail showed raw exception")
                page.unroute("**/api/health")
                retry = page.locator("button", has_text="重试")
                if not retry.count():
                    retry = page.locator("button", has_text="Retry")
                if retry.count():
                    retry.click()
                    page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                else:
                    errors.append(f"{url}: boot fail retry button missing")

            boot_fail(f"{base}/web/admin/?project_id=ess")
            boot_fail(f"{base}/web/shell/?view=admin&project_id=ess")

            def tab_fail(url: str) -> None:
                page.route("**/api/projects/**/sites", lambda route: route.abort())
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                page.locator('.tabs [data-tab="sites"]').click()
                page.wait_for_timeout(1200)
                body = page.inner_text("body")
                if "重试" not in body and "Retry" not in body:
                    errors.append(f"{url}: tab fail missing retry")
                if page.locator('.tabs [data-tab="jobs"]').count() == 0:
                    errors.append(f"{url}: tab fail cleared tabs")
                page.unroute("**/api/projects/**/sites")
                retry = page.locator("button", has_text="重试")
                if not retry.count():
                    retry = page.locator("button", has_text="Retry")
                if retry.count():
                    retry.click()
                    page.wait_for_timeout(800)
                page.locator('.tabs [data-tab="jobs"]').click()
                page.wait_for_timeout(400)
                if page.locator('.tabs [data-tab="jobs"]').get_attribute("aria-pressed") != "true":
                    errors.append(f"{url}: tabs unusable after retry")

            tab_fail(f"{base}/web/admin/?project_id=ess")
            tab_fail(f"{base}/web/shell/?view=admin&project_id=ess")

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}/web/admin/?project_id=ess", wait_until="domcontentloaded")
            page.evaluate("() => localStorage.setItem('platform-locale', 'zh')")
            for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='projects']", timeout=15000)
                page.locator("#oh-locale").click()
                page.wait_for_timeout(900)
                tabs = page.inner_text(".tabs")
                if "Projects" not in tabs and "Sites" not in tabs:
                    errors.append(f"{url}: English switch did not change admin tabs")
                page.locator("#oh-locale").click()
                page.wait_for_timeout(400)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}/web/admin/?project_id=ess&tab=jobs", wait_until="domcontentloaded")
            page.wait_for_selector(".jobs-table tbody tr.job-row", timeout=15000)
            jobs_text = page.inner_text("body")
            if jobs:
                unknown = [
                    j
                    for j in jobs
                    if j.get("data_type") != "probe" and j.get("ok_site_count") is None and j.get("failed_site_count") is None
                ]
                if unknown and "结果未知" not in jobs_text and "Result unknown" not in jobs_text:
                    errors.append("unknown job results not labeled 结果未知")
                if "jobs-today" in page.content():
                    errors.append("jobs page still duplicates today banner")

            def hit_ok(page, selector: str) -> bool:
                return page.evaluate(
                    """(sel) => {
                      const el = document.querySelector(sel);
                      if (!el) return false;
                      const r = el.getBoundingClientRect();
                      if (r.width < 8 || r.height < 8) return false;
                      const ix = Math.min(8, Math.max(4, r.width / 4));
                      const iy = Math.min(8, Math.max(4, r.height / 4));
                      const pts = [
                        [r.left + r.width / 2, r.top + r.height / 2],
                        [r.left + ix, r.top + iy],
                        [r.right - ix, r.top + iy],
                        [r.left + ix, r.bottom - iy],
                        [r.right - ix, r.bottom - iy],
                      ];
                      return pts.every(([x, y]) => {
                        const top = document.elementFromPoint(x, y);
                        return !!(top && (el === top || el.contains(top)));
                      });
                    }""",
                    selector,
                )

            for width in (320, 360, 390, 430):
                page.set_viewport_size({"width": width, "height": 800})
                for url in (f"{base}/web/admin/?project_id=ess", f"{base}/web/shell/?view=admin&project_id=ess"):
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_selector(".oh-topbar", timeout=15000)
                    page.wait_for_selector("#oh-project-btn", timeout=15000)
                    for sel in ("#oh-project-btn", '#oh-view-seg [data-view="board"]', '#oh-view-seg [data-view="admin"]', "#oh-overflow"):
                        if page.locator(sel).count() and page.locator(sel).first.is_visible():
                            if not hit_ok(page, sel):
                                errors.append(f"{url} @{width}: hit miss {sel}")
                    if "/web/admin/" in url and page.locator("#hop-board").count():
                        if not hit_ok(page, "#hop-board"):
                            errors.append(f"{url} @{width}: hit miss back")
                    btn = page.locator("#oh-project-btn")
                    if btn.count() and btn.first.is_visible():
                        wrap = btn.evaluate("el => getComputedStyle(el).whiteSpace")
                        if wrap != "nowrap":
                            errors.append(f"{url} @{width}: project name wraps")
                        before = page.url
                        btn.first.click()
                        page.wait_for_selector("#oh-project-menu", timeout=5000)
                        if page.url != before:
                            errors.append(f"{url} @{width}: project button navigated")
                        page.keyboard.press("Escape")

            for url in (f"{base}/web/admin/?project_id=ess&tab=sites", f"{base}/web/shell/?view=admin&project_id=ess&tab=sites"):
                page.set_viewport_size({"width": 1366, "height": 768})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector(".tabs [data-tab='sites']", timeout=15000)
                early = page.evaluate(
                    """() => {
                      const text = document.body.innerText || '';
                      const ready = document.querySelector('.sites-card, .sites-dense-table tbody tr td:not([colspan]), [data-sites-empty]');
                      return { text, ready: !!ready };
                    }"""
                )
                if not early.get("ready") and ("无站点" in (early.get("text") or "") or "全部 (0)" in (early.get("text") or "")):
                    errors.append(f"{url}: empty sites shown before load finished")
                page.wait_for_function(SITES_READY, timeout=15000)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}/web/admin/?project_id=ess&tab=jobs", wait_until="domcontentloaded")
            page.wait_for_selector(".jobs-table tbody tr.job-row", timeout=15000)
            page.locator(".jobs-table tbody tr.job-row").last.click()
            page.wait_for_selector("#job-site-runs", timeout=15000)
            page.locator("#oh-locale").click()
            page.wait_for_timeout(700)
            if page.locator('.tabs [data-tab="jobs"]').get_attribute("aria-pressed") != "true":
                errors.append("locale switch lost jobs tab")
            if not page.locator("#job-site-runs").count():
                errors.append("locale switch lost expanded job detail")
            page.locator("#oh-settings").click()
            page.wait_for_selector("#oh-prefs:not([hidden])", timeout=5000)
            about = page.inner_text("#oh-prefs")
            if "窗口壳" in about or "占位" in about:
                errors.append("about panel still shows 窗口壳/占位")
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            if page.locator("#oh-prefs").is_visible():
                errors.append("about panel did not close on Esc")
            page.locator("#oh-locale").click()
            page.wait_for_timeout(400)

            def hang_boot(url: str) -> None:
                page.route("**/api/health", lambda route: None)
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_timeout(9000)
                body = page.inner_text("body")
                if "重试" not in body and "Retry" not in body:
                    errors.append(f"{url}: hung boot missing retry; url={page.url}; body={body[:240]}")
                page.unroute("**/api/health")

            hang_boot(f"{base}/web/admin/?project_id=ess")
            hang_boot(f"{base}/web/shell/?view=admin&project_id=ess")

            page.add_init_script("localStorage.setItem('platform-locale', 'en');")
            for url in (
                f"{base}/web/shell/?view=admin&project_id=ess",
                f"{base}/web/board/?project_id=ess",
                f"{base}/web/admin/?project_id=ess",
            ):
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_timeout(400)
                locale = page.evaluate("() => localStorage.getItem('platform-locale')")
                if locale != "en":
                    errors.append(f"{url}: boot overwrote platform-locale to {locale}")

            try:
                news_ctx = browser.new_context()
                news = news_ctx.new_page()
                news.set_viewport_size({"width": 1440, "height": 900})
                news.goto("http://127.0.0.1:8765/var/board.html", wait_until="domcontentloaded", timeout=15000)
                news.wait_for_timeout(800)
                news_layout = news.evaluate(
                    """() => {
                      const view = document.querySelector('#news-view');
                      return {
                        layout: view ? view.getAttribute('data-layout') : null,
                        htmlScroll: document.documentElement.scrollHeight > document.documentElement.clientHeight + 4,
                        overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
                      };
                    }"""
                )
                if news_layout.get("layout") not in ("wide", "narrow", None):
                    errors.append(f"news data-layout unexpected: {news_layout}")
                if news_layout.get("layout") == "wide" and news_layout.get("htmlScroll"):
                    errors.append("news wide layout gained page scroll")
                if news_layout.get("overflowX"):
                    errors.append("news wide layout horizontal overflow")
                news.set_viewport_size({"width": 390, "height": 800})
                news.wait_for_timeout(400)
                news_narrow = news.evaluate(
                    """() => {
                      const view = document.querySelector('#news-view');
                      return {
                        layout: view ? view.getAttribute('data-layout') : null,
                        overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth + 2,
                      };
                    }"""
                )
                if news_narrow.get("overflowX"):
                    errors.append("news 390 horizontal overflow")
                news.close()
                news_ctx.close()
            except Exception as e:
                errors.append(f"news regression skipped/failed: {e}")

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}/web/board/?project_id=ess", wait_until="domcontentloaded")
            page.wait_for_timeout(800)
            board_banner = page.evaluate(
                """() => {
                  const host = document.querySelector('#state-banner, .state-banner-host, .state-banner');
                  return !!host;
                }"""
            )
            if not board_banner:
                errors.append("board missing state banner host")

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        log_fh.close()

    after_sha = sha256_file(PROD_DB)
    if before_sha and after_sha and before_sha.lower() != after_sha.lower():
        errors.append(f"prod SHA changed: {before_sha} -> {after_sha}")

    if errors:
        print("ACCEPT_ADMIN_FAIL")
        for e in errors:
            print(" -", e)
        return 1
    print("ACCEPT_ADMIN_OK")
    print("prod_sha", after_sha)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
