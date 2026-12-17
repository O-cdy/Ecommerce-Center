#!/usr/bin/env python3
"""Isolated Playwright acceptance: temp DB/port, 4 viewports × 3 pages, pagination, Admin flow."""
from __future__ import annotations

import argparse
import json
import os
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
    {"name": "390x844", "width": 390, "height": 844},
]
PAGES = ("/web/shell/", "/web/admin/", "/web/board/")
PROD_DB = ROOT / "data" / "shop_intel.sqlite3"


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
            time.sleep(0.3)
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
        from playwright.sync_api import sync_playwright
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
    # Ensure app.main binds to chosen port via CLI below

    from scripts.fixture_shop_server import start_server

    httpd = start_server("127.0.0.1", fixture_port)
    time.sleep(0.2)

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

            def on_page_error(err):
                errors.append(f"pageerror: {err}")

            def on_console(msg):
                if msg.type == "error":
                    errors.append(f"console.error: {msg.text}")

            failed_responses: list[str] = []

            def on_response(resp):
                try:
                    if resp.url.startswith(base) and resp.status >= 400:
                        # favicon 404 ignored
                        if "favicon" in resp.url:
                            return
                        failed_responses.append(f"{resp.status} {resp.url}")
                except Exception:
                    pass

            page.on("pageerror", on_page_error)
            page.on("console", on_console)
            page.on("response", on_response)

            # Four viewports × three pages
            viewport_report = []
            for vp in VIEWPORTS:
                page.set_viewport_size({"width": vp["width"], "height": vp["height"]})
                for path in PAGES:
                    page.goto(base + path, wait_until="networkidle")
                    page.wait_for_timeout(250)
                    metrics = page.evaluate(
                        """() => ({
                          scrollWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
                          clientWidth: document.documentElement.clientWidth
                        })"""
                    )
                    cut = metrics["scrollWidth"] > metrics["clientWidth"] + 2
                    if vp["width"] <= 400 and cut:
                        errors.append(f"{vp['name']} {path}: horizontal cut {metrics}")
                    viewport_report.append({"viewport": vp["name"], "path": path, "cut": cut, **metrics})

            # Admin click-through on isolated server + fixture
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(base + "/web/admin/", wait_until="networkidle")
            page.locator('button[data-tab="projects"]').click()
            page.fill("#new-id", args.project)
            page.fill("#new-name", "验收UI")
            page.click("#create-project")
            page.wait_for_timeout(700)

            page.locator('button[data-tab="sites"]').click()
            page.wait_for_timeout(400)
            page.fill("#m-brand", "FixtureUS")
            page.fill("#m-url", f"http://127.0.0.1:{fixture_port}")
            page.fill("#m-region", "US")
            page.fill("#m-currency", "USD")
            page.click("#manual-add")
            page.wait_for_timeout(800)
            probe_btn = page.locator("button[data-probe]").first
            probe_btn.wait_for(state="visible", timeout=10000)
            probe_btn.click()
            page.wait_for_selector(".pill.ok", timeout=20000)
            page.locator('button[data-tab="jobs"]').click()
            page.wait_for_timeout(400)
            page.click("#run-price")
            # Wait for job to finish (worker poll)
            for _ in range(40):
                page.wait_for_timeout(500)
                page.reload(wait_until="networkidle")
                text = page.inner_text("body")
                if "成功" in text or "partial" in text:
                    break
            page.goto(base + "/web/board/", wait_until="networkidle")
            page.select_option("#project-select", args.project)
            page.wait_for_timeout(800)

            # Pagination: fixture has 60 SKUs; default 50 → next page must change content
            page.select_option("#page-size", "50")
            page.wait_for_timeout(500)
            first_page = page.inner_text("#sku-body, #sku-cards")
            info = page.inner_text("#page-info")
            if "共 60" not in info and "60" not in info:
                # allow total from API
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
            page.click("#next-page")
            page.wait_for_timeout(600)
            second_page = page.inner_text("#sku-body, #sku-cards")
            if first_page == second_page:
                errors.append("pagination did not change page content at 50/page")
            page.select_option("#page-size", "100")
            page.wait_for_timeout(600)
            info100 = page.inner_text("#page-info")
            if "100" not in info100 and "1/" not in info100:
                errors.append(f"page-size 100 switch not reflected: {info100}")

            # 390 card visibility
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(base + "/web/board/", wait_until="networkidle")
            page.select_option("#project-select", args.project)
            page.wait_for_timeout(500)
            card = page.evaluate(
                """() => {
                  const el = document.querySelector('.sku-cards');
                  const card = document.querySelector('.sku-card');
                  const price = document.querySelector('.sku-card .price');
                  const title = document.querySelector('.sku-card .title');
                  const cs = el ? getComputedStyle(el) : null;
                  return {
                    cardsDisplay: cs ? cs.display : null,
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
