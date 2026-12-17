from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolate_shop_intel_db(tmp_path, monkeypatch):
    """Every test uses a private sqlite + raw dir; never touch data/shop_intel.sqlite3."""
    db = tmp_path / "test.sqlite3"
    raw = tmp_path / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SHOP_INTEL_DB_PATH", str(db))
    monkeypatch.setenv("SHOP_INTEL_RAW_DIR", str(raw))
    # Ensure production data file is never deleted by tests.
    prod = ROOT / "data" / "shop_intel.sqlite3"
    monkeypatch.setitem(sys.modules, "_si_prod_db_guard", str(prod))
    yield
    assert not str(db).endswith("data/shop_intel.sqlite3")
    assert Path(db).parent != (ROOT / "data")
