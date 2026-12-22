#!/usr/bin/env python3
"""Scheme-B rework accept: dual-card board, density seg, entry probe, viewports."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OH_ROOT = ROOT.parents[1]
sys.path.insert(0, str(ROOT))

PROD_DB = ROOT / "data" / "shop_intel.sqlite3"
EXPECTED_PROD_SHA = "376b0976fc637cb9eb03741742510391bb5544cd34f9618f7724de1b2b6aae8b"
ARTIFACTS = ROOT / "data" / "accept-artifacts"
DT_RE = re.compile(r"^\d{2}-\d{2} \d{2}:\d{2}$")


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


def prod_db_fingerprint() -> tuple[bool, int, float]:
    if not PROD_DB.exists():
        return False, 0, 0.0
    st = PROD_DB.stat()
    return True, st.st_size, st.st_mtime


def sha256_file(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def shot(page, name: str) -> str:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    path = ARTIFACTS / f"{name}.png"
    page.screenshot(path=str(path), full_page=False)
    return str(path.relative_to(ROOT)).replace("\\", "/")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="accept-ui")
    args = parser.parse_args()

    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as e:
        raise SystemExit("playwright not installed") from e

    before = prod_db_fingerprint()
    before_sha = sha256_file(PROD_DB)
    tmp = Path(tempfile.mkdtemp(prefix="si-accept-"))
    db_path = tmp / "accept.sqlite3"
    raw_dir = tmp / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    api_port = free_port()
    fixture_port = free_port()
    dead_port = free_port()
    base = f"http://127.0.0.1:{api_port}"

    env = os.environ.copy()
    env["SHOP_INTEL_DB_PATH"] = str(db_path)
    env["SHOP_INTEL_RAW_DIR"] = str(raw_dir)
    # Ambient shell may have DISABLE_WORKER=1; fixture accept must collect.
    env.pop("SHOP_INTEL_DISABLE_WORKER", None)

    from scripts.fixture_shop_server import start_server

    httpd = start_server("127.0.0.1", fixture_port)

    server_log = tmp / "uvicorn.log"
    log_fh = server_log.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
    )
    errors: list[str] = []
    shots: list[str] = []
    try:
        wait_health(base)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(60000)
            page.set_default_navigation_timeout(60000)
            expect.set_options(timeout=30000)

            def goto(url: str) -> None:
                page.goto(url, wait_until="commit", timeout=30000)
                page.wait_for_load_state("domcontentloaded", timeout=30000)

            def wait_shell_board(pid: str | None = None) -> None:
                expect(page.locator("#oh-topbar-root.oh-topbar, #oh-topbar-root .oh-topbar")).to_be_attached()
                expect(page.locator("#shell-rail")).to_have_count(0)
                expect(page.locator("#board-frame")).to_have_count(0)
                page.wait_for_function(
                    """() => {
                      const sel = document.getElementById('oh-project-select');
                      const badge = document.getElementById('oh-project-badge');
                      const kpi = document.getElementById('kpi-strip');
                      const hasProject = !!(badge || (sel && sel.options && sel.options.length > 0));
                      return !!(hasProject && kpi && kpi.children.length);
                    }""",
                    timeout=45000,
                )
                if pid:
                    page.evaluate(
                        """(pid) => {
                          const sel = document.getElementById('oh-project-select');
                          if (!sel) return;
                          sel.value = pid;
                          sel.dispatchEvent(new Event('change', { bubbles: true }));
                        }""",
                        pid,
                    )
                    page.wait_for_function(
                        """() => {
                          const info = document.getElementById('page-info');
                          const rows = document.querySelectorAll('#sku-table tbody tr.sku-row');
                          const cards = document.querySelectorAll('.sku-card');
                          return !!(info && (rows.length > 0 || cards.length > 0));
                        }""",
                        timeout=45000,
                    )

            def on_page_error(err):
                errors.append(f"pageerror: {err}")

            def on_console(msg):
                if msg.type != "error":
                    return
                text = msg.text or ""
                if "AbortError" in text:
                    return
                if "ERR_NAME_NOT_RESOLVED" in text or "ERR_CONNECTION" in text:
                    return
                errors.append(f"console.error: {text}")

            failed_responses: list[str] = []

            def on_response(resp):
                try:
                    if resp.url.startswith(base) and resp.status >= 400:
                        if "favicon" in resp.url:
                            return
                        failed_responses.append(f"{resp.status} {resp.url}")
                except Exception:
                    pass

            page.on("pageerror", on_page_error)
            page.on("console", on_console)
            page.on("response", on_response)

            # --- Admin seed ---
            page.set_viewport_size({"width": 1440, "height": 900})
            goto(base + "/web/admin/")
            expect(page.locator("#oh-topbar-root")).to_be_visible()
            page.wait_for_function(
                "() => document.getElementById('oh-topbar-root')?.classList.contains('oh-topbar')",
                timeout=30000,
            )
            page.locator('button[data-tab="projects"]').click()
            page.get_by_role("button", name="新建项目").click()
            expect(page.locator("#np-name")).to_be_visible()
            page.locator(".np-advanced summary").click()
            expect(page.locator("#np-id")).to_be_visible()
            page.fill("#np-id", args.project)
            page.fill("#np-name", "验收UI")
            page.get_by_role("button", name="创建").click()
            expect(page.locator("#oh-project-select, #oh-project-badge")).to_be_visible()
            page.wait_for_function(
                """(pid) => {
                  const sel = document.getElementById('oh-project-select');
                  const badge = document.getElementById('oh-project-badge');
                  if (sel) return sel.value === pid;
                  return !!(badge && badge.textContent);
                }""",
                args.project,
                timeout=15000,
            )

            page.locator('button[data-tab="sites"]').click()
            expect(page.locator(".sites-quickbar")).to_be_visible()
            page.get_by_role("button", name="+ 批量粘贴 / 手工添加").click()
            expect(page.locator(".oh-ak-drawer")).to_be_visible()
            page.get_by_role("button", name="手工单站").click()
            page.locator("#wb-man-brand").fill("Anker")
            page.locator("#wb-man-url").fill(f"http://127.0.0.1:{fixture_port}")
            page.locator("#wb-man-region").fill("US")
            page.locator(".oh-ak-drawer").get_by_role("button", name="添加").click()
            expect(page.locator(".sites-dense-table")).to_contain_text("Anker", timeout=15000)
            # Second market so region facet unlock is observable
            page.get_by_role("button", name="+ 批量粘贴 / 手工添加").click()
            expect(page.locator(".oh-ak-drawer")).to_be_visible()
            page.get_by_role("button", name="手工单站").click()
            page.locator("#wb-man-brand").fill("Anker")
            page.locator("#wb-man-url").fill(f"http://127.0.0.1:{fixture_port}/de")
            page.locator("#wb-man-region").fill("DE")
            page.locator(".oh-ak-drawer").get_by_role("button", name="添加").click()
            expect(page.locator(".sites-dense-table")).to_contain_text("DE", timeout=15000)
            # Probe each site row until both show pass
            for _ in range(4):
                btns = page.locator(".sites-dense-table tbody tr").locator("button:has-text('探测')")
                if btns.count() == 0:
                    break
                btns.first.click()
                page.wait_for_timeout(1200)
            expect(page.locator(".pill.ok").first).to_be_visible(timeout=30000)

            # Admin hides display/FX chrome
            admin_chrome = page.evaluate(
                """() => {
                  const ds = document.getElementById('display-seg');
                  const fx = document.getElementById('fx-meta') || document.querySelector('.oh-topbar__fx');
                  const hid = (el) => !el || el.hidden || getComputedStyle(el).display === 'none'
                    || el.getAttribute('data-board-chrome') === 'hidden';
                  return { displayHidden: hid(ds), fxHidden: hid(fx) };
                }"""
            )
            if not admin_chrome.get("displayHidden"):
                errors.append(f"admin should hide display-seg: {admin_chrome}")
            if not admin_chrome.get("fxHidden"):
                errors.append(f"admin should hide FX: {admin_chrome}")

            page.locator('button[data-tab="fx"]').click()
            with page.expect_response(lambda r: "/api/fx/sync" in r.url and r.request.method == "POST"):
                page.get_by_role("button", name="同步 Frankfurter").click()

            page.locator('button[data-tab="jobs"]').click()
            with page.expect_response(
                lambda r: r.url.endswith("/api/jobs") and r.request.method == "POST" and r.status == 200
            ):
                page.get_by_role("button", name="入队采集").click()

            def _job_terminal() -> bool:
                q = urllib.parse.urlencode({"project_id": args.project, "limit": 20})
                try:
                    with urllib.request.urlopen(base + "/api/jobs?" + q, timeout=5) as resp:
                        jobs = json.loads(resp.read().decode("utf-8")).get("jobs") or []
                except Exception:
                    return False
                return any(
                    j.get("data_type") == "price" and j.get("status") in ("成功", "partial", "失败")
                    for j in jobs
                )

            job_deadline = time.time() + 90
            while time.time() < job_deadline and not _job_terminal():
                time.sleep(0.4)
            if not _job_terminal():
                errors.append("job did not reach terminal status")

            # API facets.regions + IE Europe group (via analytics unit tests; probe overview)
            try:
                with urllib.request.urlopen(
                    base + f"/api/projects/{args.project}/overview?days=7", timeout=15
                ) as resp:
                    ov = json.loads(resp.read().decode())
                if "regions" not in (ov.get("facets") or {}):
                    errors.append("overview missing facets.regions")
            except Exception as e:
                errors.append(f"overview facets probe failed: {e}")

            # --- Board layout assertions helper ---
            def assert_board_layout(label: str, theme: str = "light") -> dict:
                page.evaluate(
                    f"""() => {{
                      localStorage.setItem('platform-theme', '{theme}');
                      document.documentElement.dataset.theme = '{theme}';
                    }}"""
                )
                goto(base + f"/?project_id={args.project}")
                wait_shell_board(args.project)
                info = page.evaluate(
                    """() => {
                      const kpiCard = document.querySelector('.board-kpi-card');
                      const mainCard = document.querySelector('.board-main-card');
                      const kpiStrip = document.getElementById('kpi-strip');
                      const insight = document.getElementById('insight-trigger');
                      const filter = document.getElementById('filter-bar');
                      const table = document.getElementById('table-root');
                      const pager = document.getElementById('pager');
                      const dens = document.getElementById('list-view-seg');
                      const densBtns = dens ? dens.querySelectorAll('button[data-view-mode]') : [];
                      const listViewOk = densBtns.length
                        ? [...densBtns].every((btn) => {
                            const cs = getComputedStyle(btn);
                            const singleLine = (btn.scrollHeight <= btn.clientHeight + 2)
                              && cs.whiteSpace === 'nowrap';
                            const noClip = btn.scrollWidth <= btn.clientWidth + 1;
                            const text = (btn.textContent || '').trim();
                            return singleLine && noClip && text.length >= 2 && btn.clientWidth >= 48;
                          })
                        : false;
                      const settingsSvg = document.querySelector('#oh-settings svg')?.innerHTML || '';
                      const themeSvg = document.querySelector('#oh-theme svg')?.innerHTML || '';
                      const neutral = [...document.querySelectorAll('button.th-sort[aria-sort="none"] svg')];
                      const statusDots = document.querySelectorAll('.status-dot');
                      const rows = document.querySelectorAll('#sku-table tbody tr.sku-row');
                      const pagerInner = document.querySelector('.board-pager-inner');
                      const drawer = document.getElementById('sku-drawer');
                      const tableEl = document.getElementById('sku-table');
                      const tableStyle = tableEl ? getComputedStyle(tableEl) : null;
                      const skuCells = [...document.querySelectorAll('.sku-table .col-sku .sku-text')];
                      const shortSkuOk = skuCells.every((el) => {
                        const t = (el.textContent || '').trim();
                        if (t.length <= 24) return el.scrollWidth <= el.clientWidth + 1;
                        return true;
                      });
                      const pageScroll =
                        Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)
                        > window.innerHeight + 4;
                      const tableOverflow = tableEl
                        ? tableEl.scrollWidth > (tableEl.parentElement?.clientWidth || 0) + 2
                        : false;
                      let gap2560 = false;
                      if (window.innerWidth >= 2500 && tableEl) {
                        const host = tableEl.parentElement;
                        const last = tableEl.querySelector('thead th:last-child, tbody td:last-child');
                        if (host && last) {
                          const hr = host.getBoundingClientRect();
                          const lr = last.getBoundingClientRect();
                          // 断层: last column ends far before table host right edge
                          gap2560 = hr.right - lr.right > 80;
                        }
                      }
                      const kpiRect = kpiCard?.getBoundingClientRect();
                      const insightInKpi = !!(insight && kpiCard && kpiCard.contains(insight));
                      const sameMain =
                        !!(mainCard && filter && table && pager
                          && mainCard.contains(filter) && mainCard.contains(table) && mainCard.contains(pager));
                      let pagerEnds = false;
                      if (pagerInner) {
                        const left = pagerInner.querySelector('.pager-left');
                        const right = pagerInner.querySelector('.pager-right');
                        if (left && right) {
                          const lr = left.getBoundingClientRect();
                          const rr = right.getBoundingClientRect();
                          pagerEnds = lr.left < rr.left && Math.abs(lr.top - rr.top) < 20;
                        }
                      }
                      const hardLight = [...document.querySelectorAll('.board-canvas, .sku-table, .filter-bar, .insight-trigger')]
                        .some((el) => {
                          const bg = getComputedStyle(el).backgroundColor;
                          return bg === 'rgb(255, 255, 255)' && document.documentElement.dataset.theme === 'dark';
                        });
                      return {
                        layout: document.body.getAttribute('data-layout'),
                        kpiFullWidth: !!(kpiCard && kpiRect && kpiRect.width > window.innerWidth * 0.7),
                        insightInKpi,
                        sameMain,
                        pagerEnds,
                        densityBtns: densBtns.length,
                        listViewOk,
                        listViewLabels: [...densBtns].map((b) => (b.textContent || '').trim()),
                        settingsNeTheme: settingsSvg !== themeSvg && !!settingsSvg && !!themeSvg,
                        neutralSort: neutral.length > 0,
                        statusDots: statusDots.length,
                        rowCount: rows.length,
                        pageScroll,
                        tableOverflow,
                        shortSkuOk,
                        gap2560,
                        hardLight,
                        tableLayout: tableStyle?.tableLayout || '',
                        fxOnline: !!document.querySelector('#fx-meta .oh-topbar__online, .oh-topbar__fx .oh-topbar__online'),
                        displayVisible: (() => {
                          const ds = document.getElementById('display-seg');
                          return !!(ds && !ds.hidden && getComputedStyle(ds).display !== 'none'
                            && ds.getAttribute('data-board-chrome') !== 'hidden');
                        })(),
                      };
                    }"""
                )
                if info.get("layout") != "viewport-fit" and page.viewport_size["width"] >= 1024:
                    errors.append(f"{label} layout not viewport-fit: {info}")
                if not info.get("kpiFullWidth"):
                    errors.append(f"{label} KPI card not full width: {info}")
                if not info.get("insightInKpi"):
                    errors.append(f"{label} insight not in KPI card: {info}")
                if not info.get("sameMain"):
                    errors.append(f"{label} filter/table/pager not in main oh-card: {info}")
                if not info.get("pagerEnds"):
                    errors.append(f"{label} pager not end-aligned: {info}")
                if int(info.get("densityBtns") or 0) < 2:
                    errors.append(f"{label} density dual icons missing: {info}")
                if not info.get("listViewOk"):
                    errors.append(f"{label} list-view-seg buttons clipped/wrapped: {info}")
                if not info.get("settingsNeTheme"):
                    errors.append(f"{label} settings SVG equals theme SVG: {info}")
                # Typography / no vertical clip on titles; numeric cols no horizontal clip
                typo = page.evaluate(
                    """() => {
                      const titles = [...document.querySelectorAll('#sku-table tbody .title-text')];
                      const titleOk = titles.length === 0 || titles.every((el) => {
                        const h = el.getBoundingClientRect().height;
                        return h > 12 && el.scrollHeight <= el.clientHeight + 2;
                      });
                      const cells = [...document.querySelectorAll(
                        '#sku-table tbody td.col-price, #sku-table tbody td.col-discount, #sku-table tbody td.col-avail'
                      )];
                      const numOk = cells.every((el) => el.scrollWidth <= el.clientWidth + 1);
                      const host = document.querySelector('.table-host') || document.querySelector('.sku-table-wrap');
                      let stickyOk = false;
                      if (host) {
                        const beforeTop = host.scrollTop;
                        host.scrollTop = Math.min(300, host.scrollHeight);
                        const th = document.querySelector('#sku-table thead th');
                        const wrap = host.getBoundingClientRect();
                        const tr = th ? th.getBoundingClientRect() : null;
                        const bg = th ? getComputedStyle(th).backgroundColor : '';
                        let alpha = 1;
                        const m = /rgba?\(\s*\d+\s*,\s*\d+\s*,\s*\d+(?:\s*,\s*([0-9.]+))?\s*\)/.exec(bg || '');
                        if (m && m[1] != null) alpha = Number(m[1]);
                        stickyOk = !!(th && tr && alpha >= 0.99 && Math.abs(tr.top - wrap.top) <= 1);
                        host.scrollTop = beforeTop;
                      }
                      return { titleOk, numOk, stickyOk, titleN: titles.length, cellN: cells.length };
                    }"""
                )
                if not typo.get("titleOk"):
                    errors.append(f"{label} title vertical clip: {typo}")
                if not typo.get("numOk"):
                    errors.append(f"{label} price/discount/status horizontal clip: {typo}")
                if page.viewport_size["width"] >= 1280 and not typo.get("stickyOk"):
                    errors.append(f"{label} sticky thead bleed/misalign: {typo}")
                # Pixel / scroll-state: child labels, SKU sticky, col width budget
                pixel = page.evaluate(
                    """() => {
                      const host = document.querySelector('.table-host') || document.querySelector('.sku-table-wrap');
                      const table = document.getElementById('sku-table');
                      const kids = [...document.querySelectorAll('.sku-table .child-label')];
                      const childOk = kids.every((el) => {
                        const t = (el.textContent || '').trim();
                        return t.length > 0 && el.getBoundingClientRect().width >= 60;
                      });
                      let stickyAll = true;
                      let skuSticky = true;
                      let tops = [];
                      if (host && table) {
                        const before = host.scrollTop;
                        host.scrollTop = Math.min(240, Math.max(0, host.scrollHeight - host.clientHeight));
                        const ths = [...table.querySelectorAll('thead th')];
                        tops = ths.map((th) => th.getBoundingClientRect().top);
                        stickyAll = ths.length > 0 && ths.every((th) => getComputedStyle(th).position === 'sticky')
                          && tops.every((t) => Math.abs(t - tops[0]) <= 1);
                        const skuTh = table.querySelector('thead th.col-sku');
                        skuSticky = !!(skuTh && getComputedStyle(skuTh).position === 'sticky');
                        host.scrollTop = before;
                      }
                      const tableW = table ? table.getBoundingClientRect().width : 0;
                      const skuCol = table ? table.querySelector('col.col-sku, thead th.col-sku') : null;
                      const skuW = skuCol ? skuCol.getBoundingClientRect().width : 0;
                      const skuNarrow = !tableW || skuW <= tableW * 0.22 + 1;
                      const bodyText = document.body.innerText || '';
                      const noEnAnomaly = !/placeholder_price|zero_or_negative/i.test(bodyText);
                      return { childOk, childN: kids.length, stickyAll, skuSticky, skuNarrow, noEnAnomaly, tops };
                    }"""
                )
                if page.viewport_size["width"] >= 1280:
                    if not pixel.get("stickyAll") or not pixel.get("skuSticky"):
                        errors.append(f"{label} sticky thead/SKU after scroll: {pixel}")
                    if not pixel.get("skuNarrow"):
                        errors.append(f"{label} SKU col >22% table width: {pixel}")
                if pixel.get("childN", 0) > 0 and not pixel.get("childOk"):
                    errors.append(f"{label} child-label width/empty: {pixel}")
                if not pixel.get("noEnAnomaly"):
                    errors.append(f"{label} English anomaly enum leaked: {pixel}")
                th_clip = page.evaluate(
                    """() => {
                      const ths = [...document.querySelectorAll('#sku-table thead th')];
                      const bad = ths.filter((th) => th.scrollWidth > th.clientWidth + 1)
                        .map((th) => ({ text: (th.textContent || '').trim(), sw: th.scrollWidth, cw: th.clientWidth }));
                      return { ok: bad.length === 0, bad };
                    }"""
                )
                if not th_clip.get("ok"):
                    errors.append(f"{label} thead th truncated: {th_clip}")
                if not info.get("neutralSort"):
                    errors.append(f"{label} unsorted columns missing sortNeutral: {info}")
                if int(info.get("statusDots") or 0) < 1:
                    errors.append(f"{label} status dots missing: {info}")
                if info.get("pageScroll"):
                    errors.append(f"{label} unexpected document scroll: {info}")
                if info.get("tableOverflow"):
                    errors.append(f"{label} table horizontal overflow: {info}")
                if not info.get("shortSkuOk"):
                    errors.append(f"{label} short SKU truncated: {info}")
                if info.get("gap2560"):
                    errors.append(f"{label} 2560 title/brand gap (断层): {info}")
                if theme == "dark" and info.get("hardLight"):
                    errors.append(f"{label} dark theme hard white bg: {info}")
                if info.get("tableLayout") != "fixed":
                    errors.append(f"{label} table-layout not fixed: {info}")
                if not info.get("displayVisible"):
                    errors.append(f"{label} board display-seg hidden: {info}")
                try:
                    with urllib.request.urlopen(
                        base + f"/api/projects/{args.project}/skus?limit=50", timeout=15
                    ) as resp:
                        total = int(json.loads(resp.read().decode()).get("total") or 0)
                    visible = int(info.get("rowCount") or 0)
                    if page.viewport_size["width"] >= 1280 and total >= 14 and visible < 14:
                        errors.append(f"{label} expected ≥14 rows (total={total}), got {visible}")
                except Exception as e:
                    errors.append(f"{label} row probe failed: {e}")
                return info

            # 1280 light/dark
            page.set_viewport_size({"width": 1280, "height": 800})
            assert_board_layout("1280-light", "light")
            shots.append(shot(page, "board-1280-light"))
            assert_board_layout("1280-dark", "dark")
            shots.append(shot(page, "board-1280-dark"))

            # 2560 light/dark
            page.set_viewport_size({"width": 2560, "height": 1440})
            assert_board_layout("2560-light", "light")
            shots.append(shot(page, "board-2560-light"))
            assert_board_layout("2560-dark", "dark")
            shots.append(shot(page, "board-2560-dark"))

            # Drawer top >= 48 + chart labels + variant ladder
            page.set_viewport_size({"width": 1280, "height": 800})
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            row = page.locator("#sku-table tbody tr.sku-row").first
            if row.count():
                row.click()
                expect(page.locator("#sku-drawer:not([hidden])")).to_be_visible()
                drawer_meta = page.evaluate(
                    """() => {
                      const d = document.getElementById('sku-drawer');
                      const r = d.getBoundingClientRect();
                      const labels = [...document.querySelectorAll('#sku-drawer text.pt-label')];
                      const axis = [...document.querySelectorAll('#sku-drawer text.axis-label')];
                      let overlap = false;
                      const boxes = [...labels, ...axis].map((n) => n.getBoundingClientRect());
                      for (let i = 0; i < boxes.length; i++) {
                        const a = boxes[i];
                        for (let j = i + 1; j < boxes.length; j++) {
                          const b = boxes[j];
                          const hit = !(a.right < b.left - 1 || a.left > b.right + 1 || a.bottom < b.top - 1 || a.top > b.bottom + 1);
                          if (hit) overlap = true;
                        }
                      }
                      const ladder = document.querySelector('#sku-drawer .variant-ladder, #variant-ladder');
                      return {
                        top: r.top,
                        overlap,
                        labelN: labels.length,
                        axisN: axis.length,
                        ladder: !!(ladder && !ladder.hidden),
                      };
                    }"""
                )
                if float(drawer_meta.get("top") or 0) < 47:
                    errors.append(f"drawer top < 48: {drawer_meta}")
                if drawer_meta.get("overlap"):
                    errors.append(f"chart labels overlap: {drawer_meta}")
                if not drawer_meta.get("ladder"):
                    errors.append(f"drawer variant ladder missing: {drawer_meta}")
                ladder_overflow = page.evaluate(
                    """() => {
                      const list = document.querySelector('#sku-drawer .ladder-list');
                      if (!list) return { ok: true, missing: true };
                      return {
                        ok: list.scrollWidth <= list.clientWidth + 2,
                        sw: list.scrollWidth,
                        cw: list.clientWidth,
                        sticky: !!document.querySelector('#sku-drawer .drawer-sticky-head'),
                        body: !!document.querySelector('#sku-drawer .drawer-body'),
                      };
                    }"""
                )
                if not ladder_overflow.get("ok"):
                    errors.append(f"drawer ladder horizontal overflow: {ladder_overflow}")
                if not ladder_overflow.get("missing") and (
                    not ladder_overflow.get("sticky") or not ladder_overflow.get("body")
                ):
                    errors.append(f"drawer sticky/body missing: {ladder_overflow}")
                shots.append(shot(page, "board-1280-drawer"))
                shots.append(shot(page, "board-1280-drawer-ladder"))
                page.locator("#drawer-close").click()

            # Market / country split + chips + more-filter portal
            page.set_viewport_size({"width": 1280, "height": 800})
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            filter_scroll = page.evaluate(
                """() => {
                  const bar = document.getElementById('filter-bar-row')
                    || document.querySelector('.filter-bar');
                  if (!bar) return { ok: false, missing: true };
                  return {
                    ok: bar.scrollHeight <= bar.clientHeight + 1,
                    sh: bar.scrollHeight,
                    ch: bar.clientHeight,
                    oy: getComputedStyle(bar).overflowY,
                  };
                }"""
            )
            if not filter_scroll.get("ok"):
                errors.append(f"filter-bar vertical scrollbar: {filter_scroll}")
            more_btn = page.locator("#filter-more")
            if more_btn.count():
                more_btn.click()
                page.wait_for_timeout(200)
                more_portal = page.evaluate(
                    """() => {
                      const panel = document.getElementById('filter-more-panel');
                      const btn = document.getElementById('filter-more');
                      if (!panel || panel.hidden) return { ok: false, missing: true };
                      const r = panel.getBoundingClientRect();
                      const parent = btn && btn.closest('.filter-bar, .filter-bar-host, .board-main-card');
                      const clipped = parent
                        ? (() => {
                            const pr = parent.getBoundingClientRect();
                            return r.bottom > pr.bottom + 2 || r.top < pr.top - 2;
                          })()
                        : false;
                      // Portal must be on body and fully in viewport
                      const onBody = panel.parentElement === document.body;
                      const inView = r.top >= 0 && r.bottom <= window.innerHeight + 1
                        && r.left >= 0 && r.right <= window.innerWidth + 1;
                      const selects = [...panel.querySelectorAll('select')];
                      const clickable = selects.every((s) => {
                        const sr = s.getBoundingClientRect();
                        return sr.width > 0 && sr.height > 0 && sr.bottom <= window.innerHeight + 1;
                      });
                      const fixed = getComputedStyle(panel).position === 'fixed';
                      return {
                        ok: onBody && fixed && r.height >= 180 && inView && clickable,
                        onBody, fixed, h: r.height, inView, clickable, clippedByFilter: clipped,
                        bottom: r.bottom, vh: window.innerHeight,
                      };
                    }"""
                )
                if not more_portal.get("ok"):
                    errors.append(f"more-filter portal clipped/incomplete: {more_portal}")
                page.keyboard.press("Escape")
                page.wait_for_timeout(150)
            market_sel = page.locator("#filter-market")
            if market_sel.count():
                opts = page.evaluate(
                    """() => [...document.querySelectorAll('#filter-market option')]
                      .map((o) => o.value).filter(Boolean)"""
                )
                if opts:
                    page.select_option("#filter-market", opts[0])
                    page.wait_for_timeout(500)
                    page.wait_for_function(
                        "() => location.search.includes('market=') || document.querySelector('#filter-chips')"
                    )
                    chips_ok = page.evaluate(
                        """() => {
                          const chips = document.getElementById('filter-chips');
                          const hit = document.getElementById('filter-hit');
                          return {
                            chipVisible: !!(chips && !chips.hidden),
                            hit: !!(hit && /匹配/.test(hit.textContent || '')),
                            market: document.getElementById('filter-market')?.value || '',
                            countryN: document.querySelectorAll('#filter-region option').length,
                          };
                        }"""
                    )
                    if not chips_ok.get("market"):
                        errors.append(f"market select did not stick: {chips_ok}")
                    if int(chips_ok.get("countryN") or 0) < 1:
                        errors.append(f"country facet empty after market: {chips_ok}")
                    clear_btn = page.locator("#filter-clear")
                    if clear_btn.count():
                        clear_btn.click()
                        page.wait_for_timeout(400)

            # Region facets after site select (Anker US if present)
            try:
                with urllib.request.urlopen(
                    base + f"/api/projects/{args.project}/sites", timeout=15
                ) as resp:
                    site_rows = json.loads(resp.read().decode()).get("sites") or []
                us_site = next(
                    (s for s in site_rows if (s.get("region") or "").upper() == "US"),
                    site_rows[0] if site_rows else None,
                )
                if not us_site:
                    errors.append("no sites for region facet check")
                else:
                    q = urllib.parse.urlencode({"days": 7, "site_id": us_site["id"]})
                    with urllib.request.urlopen(
                        base + f"/api/projects/{args.project}/overview?{q}", timeout=15
                    ) as resp:
                        ov_site = json.loads(resp.read().decode())
                    vals = []
                    for g in (ov_site.get("facets") or {}).get("regions") or []:
                        for r in g.get("regions") or []:
                            vals.append((r.get("value") or "").upper())
                    site_region = (us_site.get("region") or "").upper()
                    has_other = any(v and v != site_region for v in vals)
                    # Unlock: after selecting one site, markets must still include another region
                    # when multi-region SKUs exist; otherwise at least facets.regions is present.
                    multi = len({(s.get("region") or "").upper() for s in site_rows if s.get("region")}) >= 2
                    if multi and not has_other:
                        errors.append(
                            f"regions facet after site select locked: site={us_site['id']} region={site_region} vals={vals}"
                        )
                    elif "regions" not in (ov_site.get("facets") or {}):
                        errors.append("overview missing facets.regions after site select")
            except Exception as e:
                errors.append(f"regions facet after site select failed: {e}")

            # Topbar view labels follow platform-locale
            page.evaluate(
                """() => {
                  localStorage.setItem('platform-locale', 'en');
                  localStorage.setItem('news-board-ui-lang', 'en');
                }"""
            )
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            view_labels = page.evaluate(
                """() => {
                  const btns = [...document.querySelectorAll('#oh-view-seg button[data-view]')];
                  return btns.map((b) => (b.textContent || '').trim());
                }"""
            )
            if view_labels != ["Board", "Admin"]:
                errors.append(f"topbar view seg not English under locale=en: {view_labels}")
            page.evaluate(
                """() => {
                  localStorage.setItem('platform-locale', 'zh');
                  localStorage.setItem('news-board-ui-lang', 'zh');
                }"""
            )
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)

            # Dual-line variant_label on SKU rows
            dual = page.evaluate(
                """() => {
                  const rows = [...document.querySelectorAll('#sku-table tbody tr.sku-row')];
                  const withLabel = rows.filter((r) => r.querySelector('.variant-label'));
                  return { rows: rows.length, withLabel: withLabel.length };
                }"""
            )
            if int(dual.get("rows") or 0) > 0 and int(dual.get("withLabel") or 0) < 1:
                errors.append(f"SKU dual-line variant_label missing: {dual}")
            shots.append(shot(page, "board-1280-dual-line"))

            # List view toggle + product fold
            expect(page.locator("#list-view-seg button[data-view-mode='product']")).to_be_visible()
            page.locator("#list-view-seg button[data-view-mode='product']").click()
            page.wait_for_function(
                "() => document.body.dataset.listView === 'product' || location.search.includes('view_mode=product')"
            )
            page.wait_for_timeout(600)
            prod_typo = page.evaluate(
                """() => {
                  const titles = [...document.querySelectorAll('#sku-table tbody .title-text')];
                  const titleOk = titles.every((el) => el.getBoundingClientRect().height > 12
                    && el.scrollHeight <= el.clientHeight + 2);
                  const cells = [...document.querySelectorAll(
                    '#sku-table tbody td.col-price, #sku-table tbody td.col-discount, #sku-table tbody td.col-avail'
                  )];
                  const numOk = cells.every((el) => el.scrollWidth <= el.clientWidth + 1);
                  const ellipsis = cells.some((el) => (el.textContent || '').includes('…')
                    || (el.textContent || '').includes('...'));
                  return { titleOk, numOk, ellipsis, n: titles.length };
                }"""
            )
            if not prod_typo.get("titleOk") or not prod_typo.get("numOk") or prod_typo.get("ellipsis"):
                errors.append(f"product-view typography/clip: {prod_typo}")
            shots.append(shot(page, "board-1280-product-view"))
            expand_btn = page.locator("#sku-table tbody tr.product-row button.row-expand").first
            if expand_btn.count():
                expand_btn.click()
                page.wait_for_timeout(800)
                child_n = page.locator("#sku-table tbody tr.child-row.sku-row").count()
                if child_n < 1:
                    errors.append("product expand produced no child rows")
                child_labels = page.evaluate(
                    """() => {
                      const rows = [...document.querySelectorAll('#sku-table tbody tr.child-row.sku-row')];
                      return rows.map((r) => {
                        const cell = r.querySelector('td.col-title');
                        const t = (cell ? cell.innerText : '').replace(/\\s+/g, ' ').trim();
                        return t;
                      });
                    }"""
                )
                bad_kids = [t for t in child_labels if len(t) <= 1]
                if bad_kids or (child_n >= 1 and not child_labels):
                    errors.append(f"product child rows empty product-col: {child_labels[:5]}")
                shots.append(shot(page, "board-1280-product-fold"))
            page.locator("#list-view-seg button[data-view-mode='sku']").click()
            page.wait_for_function(
                "() => !location.search.includes('view_mode=product')"
            )

            # Insight popover
            page.locator("#insight-trigger").click()
            expect(page.locator("#insight-popover:not([hidden])")).to_be_visible()
            page.locator("#insight-close").click()

            # Sort cycle
            th_price = page.locator('button.th-sort[data-sort="price"]')
            if th_price.count():
                th_price.click()
                page.wait_for_function("() => location.search.includes('sort=price')")
                expect(th_price).to_have_attribute("aria-sort", "descending")

            # 390 narrow
            page.set_viewport_size({"width": 390, "height": 844})
            page.evaluate(
                """() => {
                  localStorage.setItem('platform-theme', 'light');
                  document.documentElement.dataset.theme = 'light';
                }"""
            )
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            narrow = page.evaluate(
                """() => {
                  const layout = document.body.getAttribute('data-layout');
                  const cards = document.querySelector('.sku-cards');
                  const tw = document.querySelector('.table-wrap.desktop-only');
                  const hint = document.querySelector('.kpi-strip-scroll-hint');
                  const after = hint ? getComputedStyle(hint, '::after').content : '';
                  const kpi = document.querySelector('.kpi-strip');
                  const kpiCut =
                    kpi && kpi.scrollWidth > kpi.clientWidth + 4
                      ? !(after && after !== 'none' && after !== 'normal')
                      : false;
                  const avg = [...document.querySelectorAll('.kpi-card')].find((c) =>
                    /均价|USD|avg/i.test(c.textContent || '')
                  );
                  const insight = document.getElementById('insight-trigger');
                  const dividers = [...document.querySelectorAll('.oh-topbar__divider')].filter((el) => {
                    const cs = getComputedStyle(el);
                    return cs.display !== 'none' && cs.visibility !== 'hidden';
                  });
                  return {
                    layout,
                    cardsDisp: cards ? getComputedStyle(cards).display : null,
                    tableDisp: tw ? getComputedStyle(tw).display : 'none',
                    kpiCutNoHint: kpiCut,
                    scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                    clientWidth: document.documentElement.clientWidth,
                    avgVisible: !!(avg && avg.getBoundingClientRect().width > 0),
                    insightVisible: !!(insight && !insight.hidden && insight.getBoundingClientRect().width > 0),
                    orphanDivider: dividers.length > 0,
                  };
                }"""
            )
            if narrow.get("layout") != "scroll":
                errors.append(f"390 layout expected scroll: {narrow}")
            if narrow.get("cardsDisp") == "none":
                errors.append(f"390 cards hidden: {narrow}")
            if narrow.get("tableDisp") != "none":
                errors.append(f"390 table should hide: {narrow}")
            if narrow.get("kpiCutNoHint"):
                errors.append(f"390 KPI cut without fade hint: {narrow}")
            if narrow.get("scrollWidth") > narrow.get("clientWidth", 0) + 2:
                errors.append(f"390 horizontal cut: {narrow}")
            if not narrow.get("avgVisible"):
                errors.append(f"390 avg price KPI not visible: {narrow}")
            if not narrow.get("insightVisible"):
                errors.append(f"390 insight trigger not visible: {narrow}")
            if narrow.get("orphanDivider"):
                errors.append(f"390 orphan topbar divider: {narrow}")
            shots.append(shot(page, "board-390-light"))

            # Entry connection page: online → replace into live shell
            page.set_viewport_size({"width": 1280, "height": 800})
            entry_url = (
                Path(ROOT / "index.html").as_uri()
                + f"?port={api_port}&project_id={args.project}"
            )
            goto(entry_url)
            page.wait_for_function(
                f"() => location.href.startsWith('http://127.0.0.1:{api_port}')",
                timeout=10000,
            )
            page.wait_for_function(
                "() => !!document.getElementById('kpi-strip') || !!document.getElementById('oh-topbar-root')",
                timeout=30000,
            )
            shots.append(shot(page, "entry-online-redirect"))

            # Entry degraded on dead port
            dead_entry = Path(ROOT / "index.html").as_uri() + f"?port={dead_port}"
            goto(dead_entry)
            expect(page.locator("#panel:not([hidden])")).to_be_visible(timeout=8000)
            expect(page.locator("#status")).to_contain_text("无法连接")
            shots.append(shot(page, "entry-offline-degraded"))

            def assert_list_view_seg(page_obj, label: str) -> None:
                info = page_obj.evaluate(
                    """() => {
                      const dens = document.getElementById('list-view-seg');
                      const btns = dens ? [...dens.querySelectorAll('button[data-view-mode]')] : [];
                      return {
                        n: btns.length,
                        labels: btns.map((b) => (b.textContent || '').trim()),
                        ok: btns.length >= 2 && btns.every((btn) => {
                          const cs = getComputedStyle(btn);
                          return btn.scrollWidth <= btn.clientWidth + 1
                            && btn.scrollHeight <= btn.clientHeight + 2
                            && cs.whiteSpace === 'nowrap'
                            && btn.clientWidth >= 48
                            && (btn.textContent || '').trim().length >= 2;
                        }),
                      };
                    }"""
                )
                if not info.get("ok"):
                    errors.append(f"{label} list-view-seg clipped/wrapped: {info}")

            def capture_shell_rail(page_obj, shot_name: str, label: str) -> None:
                """Click shop-intel on OHarness rail and screenshot (iframe may show entry or live)."""
                page_obj.set_viewport_size({"width": 1280, "height": 800})
                page_obj.wait_for_selector("#platform-boards .platform-board", timeout=15000)
                btn = page_obj.locator('#platform-boards .platform-board[data-id="shop-intel"]')
                if btn.count() == 0:
                    errors.append(f"{label}: shop-intel rail button missing")
                    return
                btn.click()
                page_obj.wait_for_function(
                    """() => {
                      const b = document.querySelector('#platform-boards .platform-board[data-id="shop-intel"]');
                      const f = document.getElementById('product-frame');
                      return !!(b && b.classList.contains('on') && f && f.getAttribute('data-product') === 'shop-intel');
                    }""",
                    timeout=15000,
                )
                page_obj.wait_for_timeout(2000)
                shots.append(shot(page_obj, shot_name))

            # Shell file:// rail → shop-intel
            shell_path = OH_ROOT / "var" / "shell.html"
            if shell_path.exists():
                shell_page = context.new_page()
                try:
                    shell_page.goto(shell_path.as_uri(), wait_until="domcontentloaded", timeout=30000)
                    capture_shell_rail(shell_page, "shell-file-rail", "shell-file")
                    shots.append(shot(shell_page, "shell-file-shop-intel"))
                except Exception as e:
                    errors.append(f"shell file rail fail: {e}")
                shell_page.close()
            else:
                errors.append("var/shell.html missing — cannot shoot shell-file-rail")

            # Shell http://127.0.0.1:8780 rail → shop-intel (existing http.server of OHarness root)
            shell_8780 = context.new_page()
            try:
                shell_8780.goto(
                    "http://127.0.0.1:8780/var/shell.html",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                capture_shell_rail(shell_8780, "shell-8780-rail", "shell-8780")
            except Exception as e:
                errors.append(f"shell-8780 rail fail: {e}")
            shell_8780.close()

            # --- Real prod-DB copy shots (read-only; DISABLE_WORKER) ---
            if PROD_DB.exists() and sha256_file(PROD_DB) == EXPECTED_PROD_SHA:
                copy_dir = ARTIFACTS
                copy_dir.mkdir(parents=True, exist_ok=True)
                real_db = copy_dir / "shop_intel.runtime-copy.sqlite3"
                shutil.copy2(PROD_DB, real_db)
                real_port = free_port()
                real_base = f"http://127.0.0.1:{real_port}"
                real_env = os.environ.copy()
                real_env["SHOP_INTEL_DB_PATH"] = str(real_db)
                real_env["SHOP_INTEL_RAW_DIR"] = str(tmp / "real-raw")
                Path(real_env["SHOP_INTEL_RAW_DIR"]).mkdir(parents=True, exist_ok=True)
                real_env["SHOP_INTEL_DISABLE_WORKER"] = "1"
                real_log = tmp / "uvicorn-real.log"
                real_fh = real_log.open("w", encoding="utf-8")
                real_proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(real_port),
                        "--log-level",
                        "warning",
                    ],
                    cwd=str(ROOT),
                    env=real_env,
                    stdout=real_fh,
                    stderr=subprocess.STDOUT,
                )
                try:
                    wait_health(real_base, timeout=50.0)
                    with urllib.request.urlopen(real_base + "/api/projects", timeout=10) as resp:
                        plist = json.loads(resp.read().decode()).get("projects") or []
                    pid = (plist[0]["id"] if plist else "") or ""
                    if not pid:
                        errors.append("real-db copy: no projects")
                    else:
                        real_page = context.new_page()
                        real_page.set_viewport_size({"width": 1280, "height": 800})
                        real_page.goto(
                            real_base + f"/?project_id={urllib.parse.quote(pid)}",
                            wait_until="domcontentloaded",
                            timeout=45000,
                        )
                        real_page.wait_for_function(
                            "() => !!document.getElementById('kpi-strip') && document.querySelectorAll('#sku-table tbody tr.sku-row').length > 0",
                            timeout=60000,
                        )
                        assert_list_view_seg(real_page, "real-1280")
                        shots.append(shot(real_page, "real-1280-dual-line"))
                        # Prefer EcoFlow / high-variant product if present
                        real_page.locator("#list-view-seg button[data-view-mode='product']").click()
                        real_page.wait_for_function(
                            "() => location.search.includes('view_mode=product')",
                            timeout=15000,
                        )
                        real_page.wait_for_timeout(800)
                        assert_list_view_seg(real_page, "real-1280-product")
                        shots.append(shot(real_page, "real-1280-product-view"))
                        exp = real_page.locator("#sku-table tbody tr.product-row button.row-expand").first
                        if exp.count():
                            exp.click()
                            real_page.wait_for_timeout(1000)
                            real_kids = real_page.evaluate(
                                """() => [...document.querySelectorAll('#sku-table tbody tr.child-row.sku-row td.col-title')]
                                  .map((c) => (c.innerText || '').replace(/\\s+/g, ' ').trim())"""
                            )
                            if any(len(t) <= 1 for t in (real_kids or [])):
                                errors.append(f"real product child rows empty product-col: {real_kids[:5]}")
                            shots.append(shot(real_page, "real-1280-product-fold"))
                        # Open drawer via URL deep-link (avoids row-click race after view switch)
                        with urllib.request.urlopen(
                            real_base + f"/api/projects/{urllib.parse.quote(pid)}/skus?limit=1",
                            timeout=30,
                        ) as resp:
                            sk0 = (json.loads(resp.read().decode()).get("skus") or [{}])[0]
                        vid = sk0.get("variant_id") or ""
                        if vid:
                            real_page.goto(
                                real_base
                                + f"/?project_id={urllib.parse.quote(pid)}&variant_id={urllib.parse.quote(vid)}",
                                wait_until="domcontentloaded",
                                timeout=45000,
                            )
                            real_page.wait_for_selector("#sku-drawer:not([hidden])", timeout=45000)
                            real_page.wait_for_timeout(1000)
                            shots.append(shot(real_page, "real-1280-drawer-ladder"))
                        real_page.close()
                except Exception as e:
                    errors.append(f"real-db copy shots failed: {e}")
                finally:
                    real_proc.terminate()
                    try:
                        real_proc.wait(timeout=8)
                    except Exception:
                        real_proc.kill()
                    try:
                        real_fh.close()
                    except Exception:
                        pass
                    # Ensure prod SHA unchanged after copy path
                    if sha256_file(PROD_DB) != EXPECTED_PROD_SHA:
                        errors.append("prod SHA changed after real-db copy accept path")
            elif PROD_DB.exists():
                errors.append(
                    f"skip real shots: prod SHA {sha256_file(PROD_DB)} != {EXPECTED_PROD_SHA}"
                )

            browser.close()

        if failed_responses:
            errors.extend(failed_responses)

        after = prod_db_fingerprint()
        after_sha = sha256_file(PROD_DB)
        if before != after or before_sha != after_sha:
            errors.append(
                f"production DB changed during accept: before={before}/{before_sha} after={after}/{after_sha}"
            )
        if after_sha and after_sha.lower() != EXPECTED_PROD_SHA.lower():
            errors.append(
                f"prod SHA256 mismatch: {after_sha} != {EXPECTED_PROD_SHA}"
            )
        if db_path.resolve() == PROD_DB.resolve():
            errors.append("accept used production DB path")

        report = {
            "errors": errors,
            "base": base,
            "db": str(db_path),
            "fixture_port": fixture_port,
            "shots": shots,
            "prod_db_unchanged": before == after and before_sha == after_sha,
            "prod_sha256": after_sha,
            "prod_sha_expected": EXPECTED_PROD_SHA,
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if errors:
            print("ACCEPT_BROWSER_FAIL")
            return 1
        print("ACCEPT_BROWSER_OK")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        try:
            log_fh.close()
        except Exception:
            pass
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
