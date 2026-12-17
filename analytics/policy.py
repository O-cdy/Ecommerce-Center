from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal


_ALL_NINES = re.compile(r"^9+$")


@dataclass(frozen=True)
class PricingPolicy:
    placeholder_usd_threshold: int = 100_000  # major USD units (dollars), not cents

    def anomaly_flags(
        self,
        *,
        price: int | None,
        currency: str | None,
        rate_to_usd: Decimal | float | None,
    ) -> list[str]:
        flags: list[str] = []
        if price is None or price <= 0:
            flags.append("zero_or_negative")
            return flags
        # All-nines placeholder pattern on integer minor units (e.g. 999999999)
        if _ALL_NINES.match(str(abs(int(price)))):
            flags.append("placeholder_price")
        # USD-equivalent major units
        if rate_to_usd is not None:
            usd_major = (Decimal(price) * Decimal(str(rate_to_usd))) / Decimal("100")
            if usd_major >= Decimal(self.placeholder_usd_threshold):
                if "placeholder_price" not in flags:
                    flags.append("placeholder_price")
        return flags

    def is_anomaly(self, flags: list[str]) -> bool:
        return bool(flags)

    def is_valid_promo(
        self,
        *,
        price: int | None,
        compare_at: int | None,
        anomaly_flags: list[str] | None = None,
    ) -> bool:
        if anomaly_flags and self.is_anomaly(anomaly_flags):
            return False
        if price is None or price <= 0:
            return False
        if compare_at is None:
            return False
        return compare_at > price
