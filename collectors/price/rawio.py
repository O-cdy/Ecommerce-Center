from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any


def write_json_gz(path: str | Path, payload: Any) -> Path:
    target = Path(path)
    if not str(target).endswith(".json.gz"):
        raise ValueError(f"raw payload must end with .json.gz, got {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with gzip.open(target, "wb") as f:
        f.write(data)
    return target
