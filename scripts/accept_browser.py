#!/usr/bin/env python3
"""Isolated Playwright acceptance: temp DB/port, explicit waits only (no fixed sleep)."""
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

VIEWPORTS = [
    {"name": "1920x1080", "width": 1920, "height": 1080},
    {"name": "1440x900", "width": 1440, "height": 900},
    {"name": "1366x768", "width": 1366, "height": 768},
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
    import urllib.request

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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", default="accept-ui")
    args = parser.parse_args()

    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as e:
        raise SystemExit("playwright not installed") from e

    before = prod_db_fingerprint()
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
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    errors: list[str] = []
    try:
        wait_health(base)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(20000)

            def on_page_error(err):
                errors.append(f"pageerror: {err}")

            def on_console(msg):
                if msg.type == "error":
                    # AbortError from superseded fetches is expected under AbortController.
                    if "AbortError" in (msg.text or ""):
                        return
                    errors.append(f"console.error: {msg.text}")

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
                    page.goto(base + path, wait_until="networkidle")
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
                    if vp["width"] >= 1440 and path == "/web/board/" and metrics["scrollHeight"] > metrics["innerHeight"] + 4:
                        errors.append(f"{vp['name']} {path}: vertical page scroll {metrics}")
                    viewport_report.append({"viewport": vp["name"], "path": path, "cut": cut, **metrics})

            # --- M1: narrow shell from `/` — iframe width + no horizontal overflow + rail toggle ---
            for w, h, label in ((390, 844, "390"), (768, 1024, "768")):
                page.set_viewport_size({"width": w, "height": h})
                page.goto(base + "/", wait_until="networkidle")
                expect(page.locator("#board-frame")).to_be_attached()
                expect(page.locator("body.rail-collapsed")).to_be_attached()
                shell_m = page.evaluate(
                    """() => {
                      const frame = document.getElementById('board-frame');
                      let iframeW = 0;
                      try {
                        const doc = frame && frame.contentDocument;
                        iframeW = doc ? doc.documentElement.clientWidth : 0;
                      } catch (e) { iframeW = -1; }
                      return {
                        outer: window.innerWidth,
                        iframeW,
                        scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                        clientWidth: document.documentElement.clientWidth,
                        collapsed: document.body.classList.contains('rail-collapsed'),
                      };
                    }"""
                )
                if shell_m["iframeW"] >= 0 and shell_m["iframeW"] < shell_m["outer"] - 64:
                    errors.append(f"{label} shell iframe too narrow: {shell_m}")
                if shell_m["scrollWidth"] > shell_m["clientWidth"] + 2:
                    errors.append(f"{label} shell horizontal cut: {shell_m}")
                if not shell_m["collapsed"]:
                    errors.append(f"{label} shell should default rail-collapsed: {shell_m}")
                page.locator("#rail-toggle").click()
                expect(page.locator("body:not(.rail-collapsed)")).to_be_attached()
                page.locator("#rail-toggle").click()
                expect(page.locator("body.rail-collapsed")).to_be_attached()

            # --- Admin four tabs ---
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(base + "/web/admin/", wait_until="networkidle")
            page.locator('button[data-tab="projects"]').click()
            expect(page.locator("#np-id")).to_be_visible()
            page.fill("#np-id", args.project)
            page.fill("#np-name", "验收UI")
            page.get_by_role("button", name="创建").click()
            expect(page.locator("#project-select")).to_have_value(args.project)

            page.locator('button[data-tab="sites"]').click()
            # Progressive workbench: compact quickbar + dense table (not form-first)
            expect(page.locator(".sites-quickbar")).to_be_visible()
            expect(page.locator(".sites-table-wrap")).to_be_visible()
            # Manual add via drawer
            page.get_by_role("button", name="+ 批量粘贴 / 手工添加").click()
            expect(page.locator(".sites-drawer")).to_be_visible()
            page.get_by_role("button", name="手工单站").click()
            page.locator("#wb-man-brand").fill("FixtureUS")
            page.locator("#wb-man-url").fill(f"http://127.0.0.1:{fixture_port}")
            page.locator(".sites-drawer").get_by_role("button", name="添加").click()
            expect(page.locator(".sites-dense-table")).to_contain_text("FixtureUS", timeout=15000)
            probe_btn = page.get_by_role("button", name="探测").first
            expect(probe_btn).to_be_visible()
            probe_btn.click()
            expect(page.locator(".pill.ok").first).to_be_visible(timeout=30000)
            # Segment filter clears selection: select row then switch filter
            page.locator(".sites-dense-table tbody input[type=checkbox]").first.check()
            page.locator(".sites-seg").get_by_role("button", name="pass").click()
            selected_after = page.evaluate(
                "() => document.querySelectorAll('.sites-dense-table tbody input[type=checkbox]:checked').length"
            )
            if selected_after != 0:
                errors.append(f"filter switch did not clear selection: {selected_after}")
            # Board ↔ Admin hop preserves project_id
            hop = page.locator("#hop-board")
            expect(hop).to_have_attribute("href", re.compile(rf"project_id={re.escape(args.project)}"))

            page.locator('button[data-tab="fx"]').click()
            expect(page.get_by_role("button", name="同步 Frankfurter")).to_be_visible()
            # Prefer local fallback path if network blocked — sync still returns 200
            with page.expect_response(lambda r: "/api/fx/sync" in r.url and r.request.method == "POST"):
                page.get_by_role("button", name="同步 Frankfurter").click()

            page.locator('button[data-tab="jobs"]').click()
            expect(page.get_by_role("button", name="入队采集")).to_be_visible()
            with page.expect_response(
                lambda r: r.url.endswith("/api/jobs") and r.request.method == "POST" and r.status == 200
            ):
                page.get_by_role("button", name="入队采集").click()

            import urllib.parse
            import urllib.request

            def _job_terminal() -> bool:
                q = urllib.parse.urlencode({"project_id": args.project, "limit": 20})
                with urllib.request.urlopen(base + "/api/jobs?" + q, timeout=5) as resp:
                    jobs = json.loads(resp.read().decode("utf-8")).get("jobs") or []
                return any(
                    j.get("data_type") == "price" and j.get("status") in ("成功", "partial", "失败")
                    for j in jobs
                )

            job_deadline = time.time() + 90
            while time.time() < job_deadline and not _job_terminal():
                time.sleep(0.4)
            if not _job_terminal():
                errors.append("job did not reach terminal status")
            page.locator('button[data-tab="jobs"]').click()
            page.wait_for_function(
                r"""() => [...document.querySelectorAll('table tbody tr td')]
                  .some(td => /^\d{2}-\d{2} \d{2}:\d{2}$/.test((td.textContent || '').trim())
                    || /T.*Z/.test((td.textContent || '').trim()))""",
                timeout=10000,
            )
            job_times = page.evaluate(
                """() => [...document.querySelectorAll('table tbody tr td')]
                  .map(td => (td.textContent || '').trim())
                  .filter(t => /^\\d{2}-\\d{2} \\d{2}:\\d{2}$/.test(t) || /T.*Z/.test(t) || /\\d{4}-\\d{2}-\\d{2}T/.test(t))"""
            )
            for t in job_times:
                if not DT_RE.match(t):
                    errors.append(f"admin job time not Shanghai MM-DD HH:mm: {t!r}")

            # --- M3: shell host=shell single header + pager not covering last row (1440) ---
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(base + f"/?project_id={args.project}", wait_until="networkidle")
            frame = page.frame_locator("#board-frame")
            expect(frame.locator("#page-info")).to_be_visible(timeout=20000)
            shell_board = page.evaluate(
                """() => {
                  const frame = document.getElementById('board-frame');
                  const doc = frame && frame.contentDocument;
                  if (!doc) return { ok: false, reason: 'no iframe doc' };
                  const body = doc.body;
                  const brand = doc.querySelector('.board-brand');
                  const brandDisp = brand ? getComputedStyle(brand).display : 'none';
                  const host = body ? body.getAttribute('data-host') : null;
                  const pager = doc.querySelector('#pager');
                  const tableHost = doc.querySelector('.table-host') || doc.querySelector('#table-root');
                  let pagerOk = true;
                  if (pager && tableHost) {
                    // Pager must sit below the table host box (not overlap the scrollport).
                    // Do not compare against DOM last-row — it may be scrolled out of view.
                    const pr = pager.getBoundingClientRect();
                    const th = tableHost.getBoundingClientRect();
                    pagerOk = pr.top >= th.bottom - 1;
                  }
                  return { ok: true, host, brandDisp, pagerOk };
                }"""
            )
            if not shell_board.get("ok"):
                errors.append(f"shell board iframe: {shell_board}")
            elif shell_board.get("host") != "shell":
                errors.append(f"shell board data-host expected shell: {shell_board}")
            elif shell_board.get("brandDisp") not in ("none",):
                errors.append(f"shell board brand should be hidden: {shell_board}")
            elif not shell_board.get("pagerOk"):
                errors.append(f"pager covers last table row: {shell_board}")

            # --- Board pagination / KPI / insight / drawer ---
            page.goto(base + f"/web/board/?project_id={args.project}", wait_until="networkidle")
            expect(page.locator("#project-select")).to_be_visible()
            expect(page.locator("#kpi-strip .kpi-card").first).to_be_visible()
            expect(page.locator("#page-info")).to_be_visible()
            total_ok = page.evaluate(
                """async (pid) => {
                  const r = await fetch('/api/projects/' + pid + '/skus?limit=50&offset=0');
                  const j = await r.json();
                  return j.total;
                }""",
                args.project,
            )
            if total_ok < 51:
                errors.append(f"expected >50 skus for pagination, total={total_ok}")
            first_page = page.inner_text("#table-root, #sku-cards")
            page.locator("#pager").get_by_role("button", name="下一页").click()
            expect(page.locator("#page-info")).to_contain_text("2/")
            second_page = page.inner_text("#table-root, #sku-cards")
            if first_page == second_page:
                errors.append("pagination did not change page content at 50/page")
            page.locator("#pager").get_by_role("button", name="上一页").click()
            expect(page.locator("#page-info")).to_contain_text("1/")

            # KPI disjunctive: click 降价 then assert other KPI values still visible
            up_before = page.locator("#kpi-strip .kpi-card", has_text="涨价").locator(".kpi-value").inner_text()
            page.locator("#kpi-strip .kpi-card", has_text="降价").click()
            page.wait_for_function("() => location.search.includes('kpi=down')")
            up_after = page.locator("#kpi-strip .kpi-card", has_text="涨价").locator(".kpi-value").inner_text()
            if up_before != up_after:
                errors.append(f"KPI disjunctive broken: up {up_before} -> {up_after}")
            # clear kpi for drawer
            page.locator("#kpi-strip .kpi-card", has_text="降价").click()
            page.locator("#insight-strip button", has_text="折叠").click()
            expect(page.locator("#insight-strip .insight-body")).to_have_count(0)

            # Table/card exclusivity with data present (1440 / 768 / 390)
            def assert_exclusive(label: str, width: int, height: int) -> None:
                page.set_viewport_size({"width": width, "height": height})
                page.goto(base + f"/web/board/?project_id={args.project}", wait_until="networkidle")
                expect(page.locator("#page-info")).to_be_visible()
                exclusive = page.evaluate(
                    """() => {
                      const tw = document.querySelector('.table-wrap.desktop-only');
                      const cards = document.querySelector('.sku-cards');
                      const twDisp = tw ? getComputedStyle(tw).display : 'none';
                      const cDisp = cards ? getComputedStyle(cards).display : 'none';
                      return { twDisp, cDisp, w: window.innerWidth, hasTw: !!tw, hasCards: !!cards };
                    }"""
                )
                if exclusive["w"] >= 768:
                    if exclusive["twDisp"] == "none" or exclusive["cDisp"] not in ("none",):
                        errors.append(f"{label} table/card exclusivity fail (>=768): {exclusive}")
                else:
                    if exclusive["cDisp"] == "none" or exclusive["twDisp"] != "none":
                        errors.append(f"{label} table/card exclusivity fail (<768): {exclusive}")

            assert_exclusive("1440x900", 1440, 900)
            assert_exclusive("768x900", 768, 900)
            assert_exclusive("390x844", 390, 844)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(base + f"/web/board/?project_id={args.project}", wait_until="networkidle")

            # Site facet labels must not expose raw UUID in option text
            site_labels = page.evaluate(
                """() => [...document.querySelectorAll('#filter-site option')]
                  .map(o => o.textContent || '')
                  .filter(t => t && !t.includes('全部'))"""
            )
            for lab in site_labels:
                if re.fullmatch(r"[0-9a-f]{32}.*", lab.strip(), flags=re.I):
                    errors.append(f"site dropdown exposes UUID: {lab}")

            row = page.locator("#table-root tbody tr").first
            expect(row).to_be_visible()
            # UTC+8 display: MM-DD HH:mm (not raw ISO / Z truncation)
            table_times = page.evaluate(
                """() => [...document.querySelectorAll('#table-root tbody tr td')]
                  .map(td => (td.textContent || '').trim())
                  .filter(t => /\\d{2}-\\d{2} \\d{2}:\\d{2}/.test(t) || /T.*Z/.test(t) || /\\d{4}-\\d{2}-\\d{2}T/.test(t))"""
            )
            for t in table_times:
                if not DT_RE.match(t):
                    errors.append(f"table time not Shanghai MM-DD HH:mm: {t!r}")
            row.click()
            expect(page.locator("#sku-drawer:not([hidden])")).to_be_visible()
            expect(page.locator("#drawer-prev")).to_be_visible()
            expect(page.locator("#drawer-next")).to_be_visible()
            expect(page.locator("#drawer-pos")).to_contain_text("第")
            expect(page.locator("#sku-drawer .chart-host")).to_be_visible()
            page.wait_for_function("() => location.search.includes('variant_id=')")
            drawer_times = page.evaluate(
                """() => [...document.querySelectorAll('#sku-drawer li, #sku-drawer .muted, #sku-drawer time')]
                  .map(el => (el.textContent || '').trim())
                  .flatMap(t => (t.match(/\\d{2}-\\d{2} \\d{2}:\\d{2}|\\d{4}-\\d{2}-\\d{2}T[^\\s]+/g) || []))"""
            )
            for t in drawer_times:
                if not DT_RE.match(t):
                    errors.append(f"drawer time not Shanghai MM-DD HH:mm: {t!r}")

            # Cross-page: open last row of page 1 then next → page 2
            page.locator("#drawer-close").click()
            expect(page.locator("#sku-drawer")).to_be_hidden()
            last = page.locator("#table-root tbody tr").last
            expect(last).to_be_visible()
            last.click()
            expect(page.locator("#drawer-next")).to_be_enabled()
            page1_last_vid = page.evaluate("() => new URLSearchParams(location.search).get('variant_id')")
            page.locator("#drawer-next").click()
            page.wait_for_function(
                """(prev) => {
                  const u = new URLSearchParams(location.search);
                  const vid = u.get('variant_id');
                  const info = document.querySelector('#page-info')?.textContent || '';
                  return vid && vid !== prev && info.includes('2/');
                }""",
                arg=page1_last_vid,
            )
            expect(page.locator("#sku-drawer:not([hidden])")).to_be_visible()
            expect(page.locator("#page-info")).to_contain_text("2/")

            # Chart three-state (module unit check in page — no fake points on anomaly)
            chart_modes = page.evaluate(
                """async () => {
                  const mod = await import('/web/shared/components/price-chart.js');
                  const host = document.createElement('div');
                  document.body.appendChild(host);
                  mod.renderPriceChart(host, {
                    daily: [],
                    latest: { price: 0, anomaly_flags: ['zero_or_negative'], available: true }
                  });
                  const anomaly = {
                    msg: !!host.querySelector('#chart-anomaly-msg'),
                    svg: !!host.querySelector('svg'),
                  };
                  host.replaceChildren();
                  mod.renderPriceChart(host, {
                    daily: [],
                    latest: { price: 1999, anomaly_flags: [], available: false, currency: 'USD' }
                  });
                  const oos = {
                    caption: (host.querySelector('#chart-oos-caption') || {}).textContent || '',
                    mode: (host.querySelector('svg') || {}).dataset?.mode || '',
                  };
                  host.remove();
                  return { anomaly, oos };
                }"""
            )
            if not chart_modes["anomaly"]["msg"] or chart_modes["anomaly"]["svg"]:
                errors.append(f"anomaly chart must be text-only: {chart_modes['anomaly']}")
            if "缺货" not in (chart_modes["oos"]["caption"] or "") or chart_modes["oos"]["mode"] != "oos-ref":
                errors.append(f"oos ref chart missing: {chart_modes['oos']}")

            # export host: no shell rail, board-only chrome hidden
            page.goto(base + f"/web/board/?project_id={args.project}&host=export", wait_until="networkidle")
            expect(page.locator("body")).to_have_attribute("data-host", "export")
            rail = page.locator(".shell-rail")
            if rail.count() > 0:
                errors.append("export host unexpectedly has shell-rail")

            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(base + f"/web/board/?project_id={args.project}", wait_until="networkidle")
            expect(page.locator(".sku-card .price").first).to_be_visible()
            expect(page.locator(".sku-card .title").first).to_be_visible()
            card = page.evaluate(
                """() => {
                  const el = document.querySelector('.sku-cards');
                  const card = document.querySelector('.sku-card');
                  const price = document.querySelector('.sku-card .price');
                  const title = document.querySelector('.sku-card .title');
                  const tw = document.querySelector('.table-wrap.desktop-only');
                  const cs = el ? getComputedStyle(el) : null;
                  const twDisp = tw ? getComputedStyle(tw).display : 'none';
                  return {
                    cardsDisplay: cs ? cs.display : null,
                    tableDisplay: twDisp,
                    hasCard: !!card,
                    price: price ? price.textContent : '',
                    title: title ? title.textContent : '',
                    scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                    clientWidth: document.documentElement.clientWidth
                  };
                }"""
            )
            if card["cardsDisplay"] == "none" or not card["hasCard"]:
                errors.append(f"390px cards not visible: {card}")
            if card["tableDisplay"] != "none":
                errors.append(f"390px table should be hidden: {card}")
            if not card["price"] or not card["title"]:
                errors.append(f"390px missing title/price: {card}")
            if card["scrollWidth"] > card["clientWidth"] + 2:
                errors.append(f"390px horizontal cut: {card}")

            browser.close()

        if failed_responses:
            errors.extend(failed_responses)

        after = prod_db_fingerprint()
        if before != after:
            errors.append(f"production DB changed during accept: before={before} after={after}")
        if db_path.resolve() == PROD_DB.resolve():
            errors.append("accept used production DB path")

        report = {
            "errors": errors,
            "base": base,
            "db": str(db_path),
            "fixture_port": fixture_port,
            "viewports": viewport_report,
            "prod_db_unchanged": before == after,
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
        httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
