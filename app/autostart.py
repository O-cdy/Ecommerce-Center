from __future__ import annotations

import os
from pathlib import Path

AUTOSTART_NAME = "ecommerce-center-8768.cmd"


def startup_dir() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def detect_autostart() -> dict:
    folder = startup_dir()
    if folder is None:
        return {"detected": False, "kind": "none"}
    cmd = folder / AUTOSTART_NAME
    lnk = folder / "ecommerce-center-8768.lnk"
    if cmd.exists():
        return {"detected": True, "kind": "startup_cmd", "path": str(cmd)}
    if lnk.exists():
        return {"detected": True, "kind": "startup_lnk", "path": str(lnk)}
    return {"detected": False, "kind": "none"}
