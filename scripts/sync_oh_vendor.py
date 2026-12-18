#!/usr/bin/env python3
"""Copy OHarness design-tokens + shared-ui into web/vendor/oh for offline use.

Usage:
  python scripts/sync_oh_vendor.py
  python scripts/sync_oh_vendor.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OH_ROOT = ROOT.parent.parent  # products/shop-intel -> products -> OHarness
DEST = ROOT / "web" / "vendor" / "oh"

FILES = [
    (OH_ROOT / "packages" / "design-tokens" / "tokens.css", "tokens.css"),
    (OH_ROOT / "packages" / "shared-ui" / "icons.js", "icons.js"),
    (OH_ROOT / "packages" / "shared-ui" / "topbar.js", "topbar.js"),
    (OH_ROOT / "packages" / "shared-ui" / "topbar.css", "topbar.css"),
    (OH_ROOT / "packages" / "shared-ui" / "primitives.css", "primitives.css"),
]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="exit 1 if vendor differs from packages")
    args = ap.parse_args()

    missing = [str(src) for src, _ in FILES if not src.is_file()]
    if missing:
        print("SOURCE_MISSING", *missing, sep="\n")
        return 2

    if args.check:
        bad = []
        for src, name in FILES:
            dst = DEST / name
            if not dst.is_file() or _sha(src) != _sha(dst):
                bad.append(name)
        if bad:
            print("VENDOR_DRIFT", ", ".join(bad))
            return 1
        print("VENDOR_OK")
        return 0

    DEST.mkdir(parents=True, exist_ok=True)
    for src, name in FILES:
        shutil.copy2(src, DEST / name)
        print("copied", name)
    print("SYNC_OK", DEST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
