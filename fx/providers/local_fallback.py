from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from fx.types import FxSnapshot

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_FILE = DATA_DIR / "fallback_rates.v20261217.json"


class LocalFallbackProvider:
    name = "local"

    def __init__(self, path: Path | None = None):
        self.path = path or DEFAULT_FILE

    def fetch(self, base: str = "USD") -> FxSnapshot:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        file_base = str(data.get("base") or "USD").upper()
        want = (base or "USD").upper()
        rates_raw = data.get("rates") or {}
        rates = {str(k).upper(): Decimal(str(v)) for k, v in rates_raw.items()}
        rates[file_base] = Decimal("1")
        as_of = str(data.get("as_of") or "")
        version = str(data.get("version") or self.path.stem)
        if want != file_base:
            # Rebase: rate_want_c = rate_file_c / rate_file_want
            if want not in rates or rates[want] == 0:
                raise RuntimeError(f"local fallback missing base {want}")
            pivot = rates[want]
            rates = {c: (r / pivot) for c, r in rates.items()}
            rates[want] = Decimal("1")
        return FxSnapshot(base=want, as_of=as_of, version=version, source=self.name, rates=rates)
