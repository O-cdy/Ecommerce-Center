from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DEFAULT_PORT = 8768


def shop_listen_port() -> int:
    runtime = ROOT.parent.parent / ".oharness" / "runtime.json"
    try:
        payload = json.loads(runtime.read_text(encoding="utf-8"))
        port = ((payload.get("products") or {}).get("shop-intel") or {}).get("port")
        if isinstance(port, int) and 1 <= port <= 65535:
            return port
    except (OSError, json.JSONDecodeError, TypeError, AttributeError):
        pass
    return DEFAULT_PORT


def shop_base_url() -> str:
    return f"http://127.0.0.1:{shop_listen_port()}"


def get_db_path() -> Path:
    override = os.environ.get("SHOP_INTEL_DB_PATH")
    if override:
        return Path(override)
    return DATA_DIR / "shop_intel.sqlite3"


def get_raw_dir() -> Path:
    override = os.environ.get("SHOP_INTEL_RAW_DIR")
    if override:
        return Path(override)
    return DATA_DIR / "raw"


# Lazy aliases — always re-read env so pytest can isolate per test.
class _LazyPath:
    def __init__(self, resolver):
        self._resolver = resolver

    def _p(self) -> Path:
        return self._resolver()

    def __fspath__(self) -> str:
        return str(self._p())

    def __str__(self) -> str:
        return str(self._p())

    def __truediv__(self, other):
        return self._p() / other

    def __getattr__(self, name):
        return getattr(self._p(), name)


DB_PATH = _LazyPath(get_db_path)
RAW_DIR = _LazyPath(get_raw_dir)


def ensure_data_dirs() -> None:
    get_db_path().parent.mkdir(parents=True, exist_ok=True)
    get_raw_dir().mkdir(parents=True, exist_ok=True)
