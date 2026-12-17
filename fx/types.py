from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class FxSnapshot:
    base: str
    as_of: str
    version: str
    source: str
    rates: dict[str, Decimal] = field(default_factory=dict)
    fallback_currencies: list[str] = field(default_factory=list)

    def rate_to_base(self, currency: str) -> Decimal | None:
        c = (currency or "").upper()
        b = (self.base or "").upper()
        if not c:
            return None
        if c == b:
            return Decimal("1")
        return self.rates.get(c)


@dataclass(frozen=True)
class FxQuote:
    base: str
    currency: str
    rate: Decimal
    as_of: str
    version: str
    source: str
