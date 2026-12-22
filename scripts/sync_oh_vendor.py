#!/usr/bin/env python3
"""Thin wrapper around OHarness service vendor sync."""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OH_ROOT = ROOT.parent.parent  # products/shop-intel -> products -> OHarness
DEST = ROOT / "web" / "vendor" / "oh"
KIT_DEST = ROOT / "web" / "vendor" / "oh-admin-kit"
SYNC = OH_ROOT / "tools" / "sync_shared_ui.py"
KIT_SYNC = OH_ROOT / "tools" / "sync_admin_kit.py"
KIT_SRC = OH_ROOT / "packages" / "admin-kit" / "src"
NAMES = [
    "tokens.css",
    "icons.js",
    "i18n.js",
    "topbar.js",
    "delta-badge.js",
    "info-tip.js",
    "pagination-bar.js",
    "layout.css",
    "topbar.css",
    "primitives.css",
    "kpi-card.css",
    "rank-list.css",
    "delta-badge.css",
    "info-tip.css",
    "pagination-bar.css",
]
KIT_NAMES = [
    "dom.js",
    "http.js",
    "query-state.js",
    "page-frame.js",
    "state-banner.js",
    "pagination.js",
    "format-time.js",
    "status-badge.js",
    "format-error.js",
    "table.js",
    "toast.js",
    "confirm-dialog.js",
    "side-drawer.js",
    "page-frame.css",
]


def _src(name: str) -> Path:
    if name == "tokens.css":
        return OH_ROOT / "packages" / "design-tokens" / "tokens.css"
    return OH_ROOT / "packages" / "shared-ui" / name


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if vendor differs from packages")
    args = ap.parse_args()

    if args.check:
        bad = []
        for name in NAMES:
            src = _src(name)
            dst = DEST / name
            if not src.is_file() or not dst.is_file() or _sha(src) != _sha(dst):
                bad.append(name)
        for name in KIT_NAMES:
            src = KIT_SRC / name
            dst = KIT_DEST / name
            if not src.is_file() or not dst.is_file() or _sha(src) != _sha(dst):
                bad.append("oh-admin-kit/" + name)
        if bad:
            print("VENDOR_DRIFT", ", ".join(bad))
            return 1
        print("VENDOR_OK")
        return 0

    shared = subprocess.call(
        [sys.executable, "-B", str(SYNC), "--mode", "service", "--dest", str(DEST)],
        cwd=str(OH_ROOT),
    )
    if shared:
        return shared
    return subprocess.call(
        [sys.executable, "-B", str(KIT_SYNC), "--mode", "service", "--dest", str(KIT_DEST)],
        cwd=str(OH_ROOT),
    )


if __name__ == "__main__":
    raise SystemExit(main())
