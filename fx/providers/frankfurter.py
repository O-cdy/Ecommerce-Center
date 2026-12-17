from __future__ import annotations

import json
import urllib.error
import urllib.request
from decimal import Decimal

from fx.types import FxSnapshot

FRANKFURTER_URL = "https://api.frankfurter.app/latest"
DEFAULT_TIMEOUT = 8.0


class FrankfurterProvider:
    name = "frankfurter"

    def __init__(self, *, timeout: float = DEFAULT_TIMEOUT, opener=None):
        self.timeout = timeout
        self._opener = opener  # injectable for tests: callable(url, timeout) -> bytes

    def fetch(self, base: str = "USD") -> FxSnapshot:
        base_u = (base or "USD").upper()
        url = f"{FRANKFURTER_URL}?from={base_u}"
        if self._opener is not None:
            raw = self._opener(url, self.timeout)
        else:
            try:
                with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                    if getattr(resp, "status", 200) and int(getattr(resp, "status", 200)) >= 400:
                        raise RuntimeError(f"frankfurter HTTP {resp.status}")
                    raw = resp.read()
            except urllib.error.HTTPError as e:
                raise RuntimeError(f"frankfurter HTTP {e.code}") from e
            except Exception as e:
                raise RuntimeError(f"frankfurter fetch failed: {e}") from e
        data = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
        as_of = str(data.get("date") or "")
        rates_raw = data.get("rates") or {}
        rates = {str(k).upper(): Decimal(str(v)) for k, v in rates_raw.items()}
        rates[base_u] = Decimal("1")
        version = f"frankfurter-{as_of or 'unknown'}"
        return FxSnapshot(base=base_u, as_of=as_of, version=version, source=self.name, rates=rates)
