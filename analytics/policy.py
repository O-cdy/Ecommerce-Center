from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class PricingPolicy:
    """Anomaly rules: zero/negative, or USD-equivalent major units >= threshold.

    No digit-pattern heuristics (all-nines etc.) — those mis-kill $9.99 / $99.99 retail.
    When rate_to_usd is None, skip placeholder check (safe degrade: not placeholder).
    """

    placeholder_usd_threshold: int = 100_000  # major USD units (dollars), not cents

    def anomaly_flags(
        self,
        *,
        price: int | None,
        currency: str | None = None,
        rate_to_usd: Decimal | float | None = None,
    ) -> list[str]:
        flags: list[str] = []
        if price is None or price <= 0:
            flags.append("zero_or_negative")
            return flags
        # Missing FX: do not invent placeholder; caller excludes from cross-currency aggregates.
        if rate_to_usd is None:
            return flags
        try:
            usd_major = (Decimal(price) * Decimal(str(rate_to_usd))) / Decimal("100")
        except Exception:
            return flags
        if usd_major >= Decimal(self.placeholder_usd_threshold):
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
