#!/usr/bin/env python3
"""Playwright acceptance: zero pageerror/console.error + Admin click-through + 4 viewports."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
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


def wait_health(base: str, timeout: float = 30.0) -> None:
    import urllib.request

    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise SystemExit(f"server not healthy at {base}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8767")
    parser.add_argument("--start-server", action="store_true")
    parser.add_argument("--project", default="accept-ui")
    args = parser.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("playwright not installed; pip install playwright && playwright install chromium") from e

    proc = None
    if args.start_server:
        proc = subprocess.Popen(
            [sys.executable, "-m", "app.main"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    try:
        wait_health(args.base)
        errors: list[str] = []
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context()
            page = context.new_page()

            def on_page_error(err):
                errors.append(f"pageerror: {err}")

            def on_console(msg):
                if msg.type == "error":
                    errors.append(f"console.error: {msg.text}")

            page.on("pageerror", on_page_error)
            page.on("console", on_console)

            for path in ("/web/shell/", "/web/board/", "/web/admin/"):
                page.goto(args.base + path, wait_until="networkidle")
                page.wait_for_timeout(500)

            # Admin click-through against fixture shop on :8768
            from scripts.fixture_shop_server import start_server

            httpd = start_server("127.0.0.1", 8768)
            time.sleep(0.3)
            try:
                page.goto(args.base + "/web/admin/", wait_until="networkidle")
                page.locator('button[data-tab="projects"]').click()
                page.fill("#new-id", args.project)
                page.fill("#new-name", "验收UI")
                page.click("#create-project")
                page.wait_for_timeout(800)

                page.locator('button[data-tab="sites"]').click()
                page.wait_for_timeout(500)
                page.fill("#m-brand", "FixtureUS")
                page.fill("#m-url", "http://127.0.0.1:8768")
                page.fill("#m-region", "US")
                page.click("#manual-add")
                page.wait_for_timeout(1000)
                probe_btn = page.locator("button[data-probe]").first
                probe_btn.wait_for(state="visible", timeout=10000)
                probe_btn.click()
                page.wait_for_timeout(3000)
                page.wait_for_selector(".pill.ok", timeout=15000)
                page.locator('button[data-tab="jobs"]').click()
                page.wait_for_timeout(500)
                page.click("#run-price")
                page.wait_for_timeout(4000)

                page.goto(args.base + "/web/board/", wait_until="networkidle")
                page.select_option("#project-select", args.project)
                page.wait_for_timeout(1000)
                body_text = page.inner_text("body")
                if "899" not in body_text and "DELTA" not in body_text.upper():
                    errors.append(f"board did not show collected price after admin flow: {body_text[:240]}")
            finally:
                httpd.shutdown()

            viewport_report = []
            for vp in VIEWPORTS:
                page.set_viewport_size({"width": vp["width"], "height": vp["height"]})
                page.goto(args.base + "/web/board/", wait_until="networkidle")
                page.wait_for_timeout(400)
                metrics = page.evaluate(
                    """() => {
                      const doc = document.documentElement;
                      const body = document.body;
                      return {
                        scrollWidth: Math.max(doc.scrollWidth, body.scrollWidth),
                        clientWidth: doc.clientWidth,
                        overflowX: getComputedStyle(body).overflowX,
                        hasCards: !!document.querySelector('.sku-cards'),
                        cardsVisible: (() => {
                          const el = document.querySelector('.sku-cards');
                          if (!el) return false;
                          return getComputedStyle(el).display !== 'none';
                        })(),
                        firstPriceText: (document.querySelector('.sku-card .price') || document.querySelector('td'))?.textContent || ''
                      };
                    }"""
                )
                cut = metrics["scrollWidth"] > metrics["clientWidth"] + 2
                if vp["width"] <= 400 and cut:
                    errors.append(f"{vp['name']}: horizontal overflow/cut detected {metrics}")
                viewport_report.append({"viewport": vp["name"], "cut": cut, **metrics})

            browser.close()

        report = {"errors": errors, "viewports": viewport_report}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if errors:
            print("ACCEPT_BROWSER_FAIL")
            return 1
        print("ACCEPT_BROWSER_OK")
        return 0
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
