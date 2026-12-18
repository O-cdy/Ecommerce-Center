#!/usr/bin/env python3
"""Isolated Playwright acceptance for scheme-B same-page shell (no iframe/rail)."""
from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

VIEWPORTS = [
    {"name": "1920x1080", "width": 1920, "height": 1080},
    {"name": "1440x900", "width": 1440, "height": 900},
    {"name": "1366x768", "width": 1366, "height": 768},
    {"name": "1280x800", "width": 1280, "height": 800},
    {"name": "768x1024", "width": 768, "height": 1024},
    {"name": "390x844", "width": 390, "height": 844},
]
PAGES = ("/web/shell/", "/web/admin/", "/web/board/")
PROD_DB = ROOT / "data" / "shop_intel.sqlite3"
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
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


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
    base = f"http://127.0.0.1:{api_port}"

    env = os.environ.copy()
    env["SHOP_INTEL_DB_PATH"] = str(db_path)
    env["SHOP_INTEL_RAW_DIR"] = str(raw_dir)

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
                      const sel = document.getElementById('project-select');
                      const kpi = document.getElementById('kpi-strip');
                      return !!(sel && sel.options && sel.options.length > 0 && kpi && kpi.children.length);
                    }""",
                    timeout=45000,
                )
                if pid:
                    page.select_option("#project-select", pid)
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

            viewport_report = []
            for vp in VIEWPORTS:
                page.set_viewport_size({"width": vp["width"], "height": vp["height"]})
                for path in PAGES:
                    goto(base + path)
                    expect(page.locator("body")).to_be_visible()
                    metrics = page.evaluate(
                        """() => ({
                          scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                          clientWidth: document.documentElement.clientWidth,
                          scrollHeight: document.documentElement.scrollHeight,
                          innerHeight: window.innerHeight
                        })"""
                    )
                    cut = metrics["scrollWidth"] > metrics["clientWidth"] + 2
                    if vp["width"] <= 400 and cut:
                        errors.append(f"{vp['name']} {path}: horizontal cut {metrics}")
                    viewport_report.append({"viewport": vp["name"], "path": path, "cut": cut, **metrics})

            # --- Admin seed: project + site + collect ---
            page.set_viewport_size({"width": 1440, "height": 900})
            goto(base + "/web/admin/")
            expect(page.locator("#oh-topbar-root")).to_be_visible()
            page.wait_for_function(
                "() => document.getElementById('oh-topbar-root')?.classList.contains('oh-topbar')",
                timeout=30000,
            )
            expect(page.locator("#hop-board")).to_have_attribute(
                "href", re.compile(r"/web/shell/\?view=board")
            )
            page.locator('button[data-tab="projects"]').click()
            expect(page.locator("#np-id")).to_be_visible()
            page.fill("#np-id", args.project)
            page.fill("#np-name", "验收UI")
            page.get_by_role("button", name="创建").click()
            expect(page.locator("#project-select")).to_have_value(args.project)

            page.locator('button[data-tab="sites"]').click()
            expect(page.locator(".sites-quickbar")).to_be_visible()
            page.get_by_role("button", name="+ 批量粘贴 / 手工添加").click()
            expect(page.locator(".sites-drawer")).to_be_visible()
            page.get_by_role("button", name="手工单站").click()
            page.locator("#wb-man-brand").fill("FixtureUS")
            page.locator("#wb-man-url").fill(f"http://127.0.0.1:{fixture_port}")
            page.locator(".sites-drawer").get_by_role("button", name="添加").click()
            expect(page.locator(".sites-dense-table")).to_contain_text("FixtureUS", timeout=15000)
            page.get_by_role("button", name="探测").first.click()
            expect(page.locator(".pill.ok").first).to_be_visible(timeout=30000)

            page.locator('button[data-tab="fx"]').click()
            expect(page.get_by_role("button", name="同步 Frankfurter")).to_be_visible()
            with page.expect_response(lambda r: "/api/fx/sync" in r.url and r.request.method == "POST"):
                page.get_by_role("button", name="同步 Frankfurter").click()

            page.locator('button[data-tab="jobs"]').click()
            expect(page.get_by_role("button", name="入队采集")).to_be_visible()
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
            try:
                with urllib.request.urlopen(
                    base + f"/api/projects/{args.project}/skus?limit=1", timeout=15
                ) as resp:
                    sku_probe = json.loads(resp.read().decode("utf-8"))
                if int(sku_probe.get("total") or 0) < 1:
                    errors.append(f"post-job skus empty: {sku_probe}")
            except Exception as e:
                errors.append(f"post-job skus probe failed: {e}")

            # --- Same-page shell: topbar + board, no rail/iframe ---
            for w, h, label in (
                (1280, 800, "1280"),
                (1228, 800, "1280-minus-rail"),  # ~1280-52 simulated platform rail
                (1366, 768, "1366"),
                (1440, 900, "1440"),
            ):
                page.set_viewport_size({"width": w, "height": h})
                goto(base + f"/?project_id={args.project}")
                wait_shell_board(args.project)
                desk = page.evaluate(
                    """() => {
                      const layout = document.body.getAttribute('data-layout');
                      const filter = document.querySelector('.filter-bar');
                      const pager = document.querySelector('#pager');
                      const tableHost = document.querySelector('.table-host') || document.querySelector('#table-root');
                      const rows = document.querySelectorAll('#sku-table tbody tr.sku-row');
                      const filterCut = filter ? filter.scrollWidth > filter.clientWidth + 1 : false;
                      const pageScroll =
                        Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)
                        > window.innerHeight + 4;
                      let pagerOk = true;
                      if (pager && tableHost) {
                        const pr = pager.getBoundingClientRect();
                        const th = tableHost.getBoundingClientRect();
                        pagerOk = pr.top >= th.bottom - 1;
                      }
                      return {
                        layout,
                        filterCut,
                        pageScroll,
                        pagerOk,
                        rowCount: rows.length,
                        hasTopbar: !!(document.getElementById('oh-topbar-root') && document.getElementById('oh-topbar-root').classList.contains('oh-topbar')),
                        hasRail: !!document.getElementById('shell-rail'),
                        hasFrame: !!document.getElementById('board-frame'),
                        hasViewSeg: !!document.getElementById('oh-view-seg'),
                        hasTheme: !!document.getElementById('oh-theme'),
                        hasLocale: !!document.getElementById('oh-locale'),
                        hasExport: !!document.getElementById('oh-export'),
                      };
                    }"""
                )
                if desk.get("layout") != "viewport-fit":
                    errors.append(f"{label} data-layout expected viewport-fit: {desk}")
                if desk.get("filterCut"):
                    errors.append(f"{label} filter-bar clipped: {desk}")
                if desk.get("pageScroll"):
                    errors.append(f"{label} unexpected page scroll: {desk}")
                if not desk.get("pagerOk"):
                    errors.append(f"{label} pager placement: {desk}")
                if desk.get("hasRail") or desk.get("hasFrame"):
                    errors.append(f"{label} residual rail/iframe: {desk}")
                if not (desk.get("hasTopbar") and desk.get("hasViewSeg") and desk.get("hasTheme") and desk.get("hasLocale")):
                    errors.append(f"{label} topbar incomplete: {desk}")
                if w >= 1280:
                    try:
                        with urllib.request.urlopen(
                            base + f"/api/projects/{args.project}/skus?limit=50", timeout=15
                        ) as resp:
                            total = int(json.loads(resp.read().decode()).get("total") or 0)
                        visible = int(desk.get("rowCount") or 0)
                        if total >= 14 and visible < 14:
                            errors.append(f"{label} expected ≥14 visible rows (total={total}), got {visible}")
                        elif total > 0 and visible == 0:
                            errors.append(f"{label} table rendered 0 rows but API total={total}: {desk}")
                    except Exception as e:
                        errors.append(f"{label} row count probe failed: {e}")

            # Price column no truncation @1280
            page.set_viewport_size({"width": 1280, "height": 800})
            goto(base + f"/web/board/?project_id={args.project}")
            expect(page.locator("#page-info")).to_be_visible(timeout=30000)
            price_fit = page.evaluate(
                """() => {
                  const cells = [...document.querySelectorAll('.sku-table .col-price .price-main')];
                  if (!cells.length) return { ok: false, reason: 'no price cells' };
                  for (const el of cells) {
                    if (el.scrollWidth > el.clientWidth + 1) {
                      return { ok: false, reason: el.textContent, sw: el.scrollWidth, cw: el.clientWidth };
                    }
                  }
                  return { ok: true, n: cells.length };
                }"""
            )
            if not price_fit.get("ok"):
                errors.append(f"price column truncated: {price_fit}")

            # Header sort aria-sort cycle
            th_price = page.locator('button.th-sort[data-sort="price"]')
            if th_price.count():
                th_price.click()
                page.wait_for_function("() => location.search.includes('sort=price')")
                expect(th_price).to_have_attribute("aria-sort", "descending")
                th_price.click()
                page.wait_for_function("() => /order=asc/.test(location.search)")
                expect(th_price).to_have_attribute("aria-sort", "ascending")

            # Region filter present
            expect(page.locator("#filter-region")).to_be_attached()

            # Insight popover (0 or N)
            expect(page.locator("#insight-trigger")).to_be_visible()
            page.locator("#insight-trigger").click()
            expect(page.locator("#insight-popover:not([hidden])")).to_be_visible()
            page.locator("#insight-close").click()
            expect(page.locator("#insight-popover")).to_be_hidden()

            # Density toggle
            expect(page.locator("#density-toggle")).to_be_visible()
            page.locator("#density-toggle").click()

            # KPI / pagination
            expect(page.locator("#kpi-strip .kpi-card").first).to_be_visible()
            total_ok = page.evaluate(
                """async (pid) => {
                  const r = await fetch('/api/projects/' + pid + '/skus?limit=50&offset=0');
                  const j = await r.json();
                  return j.total;
                }""",
                args.project,
            )
            if total_ok >= 51:
                first_page = page.inner_text("#table-root, #sku-cards")
                page.locator("#pager").get_by_role("button", name="下一页").click()
                expect(page.locator("#page-info")).to_contain_text("2/")
                second_page = page.inner_text("#table-root, #sku-cards")
                if first_page == second_page:
                    errors.append("pagination did not change page content at 50/page")
                page.locator("#pager").get_by_role("button", name="上一页").click()
                expect(page.locator("#page-info")).to_contain_text("1/")

            # Drawer day-delta not bare dash when prev exists
            row = page.locator("#table-root tbody tr.sku-row").first
            if row.count():
                row.click()
                expect(page.locator("#sku-drawer:not([hidden])")).to_be_visible()
                drawer_txt = page.locator("#sku-drawer").inner_text()
                if "日变幅" in drawer_txt and "日变幅 —" in drawer_txt:
                    # soft: only fail if API has prev_price
                    vid = page.evaluate("() => new URLSearchParams(location.search).get('variant_id')")
                    if vid:
                        try:
                            with urllib.request.urlopen(
                                base + f"/api/projects/{args.project}/skus/{vid}", timeout=15
                            ) as resp:
                                detail = json.loads(resp.read().decode())
                            prev = (detail.get("latest") or {}).get("prev_price")
                            if prev is not None and "日变幅 —" in drawer_txt:
                                errors.append(f"drawer day-delta is — but prev_price={prev}")
                        except Exception as e:
                            errors.append(f"drawer prev_price probe: {e}")
                page.locator("#drawer-close").click()

            # Theme / locale persist
            page.locator("#oh-theme").click()
            theme1 = page.evaluate("() => localStorage.getItem('platform-theme')")
            page.reload()
            page.wait_for_function(
                "() => document.getElementById('oh-topbar-root')?.classList.contains('oh-topbar')",
                timeout=30000,
            )
            theme2 = page.evaluate("() => localStorage.getItem('platform-theme')")
            if theme1 != theme2:
                errors.append(f"theme not persisted: {theme1} -> {theme2}")
            page.locator("#oh-locale").click()
            loc1 = page.evaluate("() => localStorage.getItem('platform-locale')")
            page.reload()
            page.wait_for_function(
                "() => document.getElementById('oh-topbar-root')?.classList.contains('oh-topbar')",
                timeout=30000,
            )
            loc2 = page.evaluate("() => localStorage.getItem('platform-locale')")
            if loc1 != loc2:
                errors.append(f"locale not persisted: {loc1} -> {loc2}")

            # color-scheme on dark
            page.evaluate(
                """() => {
                  localStorage.setItem('platform-theme', 'dark');
                  document.documentElement.dataset.theme = 'dark';
                }"""
            )
            page.reload()
            page.wait_for_function(
                "() => document.documentElement.dataset.theme === 'dark'",
                timeout=30000,
            )
            cs = page.evaluate("() => getComputedStyle(document.documentElement).colorScheme")
            if "dark" not in (cs or ""):
                errors.append(f"dark color-scheme missing: {cs!r}")

            # Export host hides project/settings/export
            goto(base + f"/web/board/?project_id={args.project}&host=export")
            expect(page.locator("body")).to_have_attribute("data-host", "export")
            exp = page.evaluate(
                """() => ({
                  settings: !!document.getElementById('oh-settings'),
                  exportBtn: !!document.getElementById('oh-export'),
                  viewSeg: !!document.getElementById('oh-view-seg'),
                  project: !!document.getElementById('project-select'),
                })"""
            )
            if exp["settings"] or exp["exportBtn"] or exp["viewSeg"] or exp["project"]:
                errors.append(f"export should hide project/settings/view/export: {exp}")

            # Shell view switch same-page
            page.set_viewport_size({"width": 1440, "height": 900})
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            page.locator('#oh-view-seg button[data-view="admin"]').click()
            page.wait_for_function("() => location.search.includes('view=admin')", timeout=15000)
            expect(page.locator('button[data-tab="projects"]')).to_be_visible()
            expect(page.locator("#board-frame")).to_have_count(0)
            page.locator('#oh-view-seg button[data-view="board"]').click()
            page.wait_for_function(
                "() => !location.search.includes('view=admin') && !!document.getElementById('kpi-strip')",
                timeout=15000,
            )

            # 390: no product rail; cards + topbar overflow; card sort controls
            page.set_viewport_size({"width": 390, "height": 844})
            goto(base + f"/?project_id={args.project}")
            wait_shell_board(args.project)
            narrow = page.evaluate(
                """() => {
                  const layout = document.body.getAttribute('data-layout');
                  const cards = document.querySelector('.sku-cards');
                  const tw = document.querySelector('.table-wrap.desktop-only');
                  const sort = document.querySelector('.card-sort-field');
                  return {
                    layout,
                    hasRail: !!document.getElementById('shell-rail'),
                    cardsDisp: cards ? getComputedStyle(cards).display : null,
                    tableDisp: tw ? getComputedStyle(tw).display : 'none',
                    sortDisp: sort ? getComputedStyle(sort).display : null,
                    overflowBtn: !!document.getElementById('oh-overflow'),
                    scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                    clientWidth: document.documentElement.clientWidth,
                  };
                }"""
            )
            if narrow.get("layout") != "scroll":
                errors.append(f"390 layout expected scroll: {narrow}")
            if narrow.get("hasRail"):
                errors.append(f"390 must not have product rail: {narrow}")
            if narrow.get("cardsDisp") == "none":
                errors.append(f"390 cards hidden: {narrow}")
            if narrow.get("tableDisp") != "none":
                errors.append(f"390 table should hide: {narrow}")
            if narrow.get("scrollWidth") > narrow.get("clientWidth", 0) + 2:
                errors.append(f"390 horizontal cut: {narrow}")

            # Table/card exclusivity @1024 boundary
            def assert_exclusive(label: str, width: int, height: int) -> None:
                page.set_viewport_size({"width": width, "height": height})
                goto(base + f"/web/board/?project_id={args.project}")
                expect(page.locator("#page-info")).to_be_visible()
                exclusive = page.evaluate(
                    """() => {
                      const tw = document.querySelector('.table-wrap.desktop-only');
                      const cards = document.querySelector('.sku-cards');
                      const twDisp = tw ? getComputedStyle(tw).display : 'none';
                      const cDisp = cards ? getComputedStyle(cards).display : 'none';
                      return { twDisp, cDisp, w: window.innerWidth };
                    }"""
                )
                if exclusive["w"] >= 1024:
                    if exclusive["twDisp"] == "none" or exclusive["cDisp"] not in ("none",):
                        errors.append(f"{label} table/card exclusivity fail (>=1024): {exclusive}")
                else:
                    if exclusive["cDisp"] == "none" or exclusive["twDisp"] != "none":
                        errors.append(f"{label} table/card exclusivity fail (<1024): {exclusive}")

            assert_exclusive("1440", 1440, 900)
            assert_exclusive("1024", 1024, 800)
            assert_exclusive("1023", 1023, 800)
            assert_exclusive("390", 390, 844)

            browser.close()

        if failed_responses:
            errors.extend(failed_responses)

        after = prod_db_fingerprint()
        after_sha = sha256_file(PROD_DB)
        if before != after or before_sha != after_sha:
            errors.append(
                f"production DB changed during accept: before={before}/{before_sha} after={after}/{after_sha}"
            )
        if db_path.resolve() == PROD_DB.resolve():
            errors.append("accept used production DB path")

        report = {
            "errors": errors,
            "base": base,
            "db": str(db_path),
            "fixture_port": fixture_port,
            "viewports": viewport_report,
            "prod_db_unchanged": before == after and before_sha == after_sha,
            "prod_sha256": after_sha,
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
