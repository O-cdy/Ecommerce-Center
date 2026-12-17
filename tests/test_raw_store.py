from __future__ import annotations

import time
from pathlib import Path

from storage.raw_store import purge_raw, read_json_gz, write_json_gz


def test_write_read_json_gz(tmp_path: Path):
    path = tmp_path / "page-1.json.gz"
    write_json_gz(path, {"products": [{"handle": "a"}]})
    assert path.exists()
    data = read_json_gz(path)
    assert data["products"][0]["handle"] == "a"


def test_write_rejects_non_gz(tmp_path: Path):
    try:
        write_json_gz(tmp_path / "page.json", {"x": 1})
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_purge_raw_by_age(tmp_path: Path):
    old = tmp_path / "old.json.gz"
    new = tmp_path / "new.json.gz"
    write_json_gz(old, {"old": True})
    write_json_gz(new, {"new": True})
    old_mtime = time.time() - 70 * 86400
    import os

    os.utime(old, (old_mtime, old_mtime))
    removed = purge_raw(tmp_path, older_than_days=60)
    assert removed == 1
    assert not old.exists()
    assert new.exists()
