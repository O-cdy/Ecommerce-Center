from __future__ import annotations

import gzip
import json
import time
from pathlib import Path
from typing import Any


def write_json_gz(path: str | Path, payload: Any) -> Path:
    target = Path(path)
    if target.suffix != ".gz" or not str(target).endswith(".json.gz"):
        raise ValueError(f"raw payload must end with .json.gz, got {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(target, "wb") as f:
        f.write(data)
    return target


def read_json_gz(path: str | Path) -> Any:
    with gzip.open(path, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def purge_raw(root: str | Path, older_than_days: int = 60) -> int:
    root_path = Path(root)
    if not root_path.exists():
        return 0
    cutoff = time.time() - older_than_days * 86400
    removed = 0
    for p in root_path.rglob("*.json.gz"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink(missing_ok=True)
                removed += 1
        except OSError:
            continue
    return removed
