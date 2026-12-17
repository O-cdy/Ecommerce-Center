from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from fx.types import FxSnapshot


def convert_amount(
    amount: int | Decimal,
    *,
    from_currency: str,
    to_currency: str,
    snapshot: FxSnapshot,
) -> int | None:
    """Convert integer minor units (cents) via snapshot rates; ROUND_HALF_UP.

    Snapshot rates are quoted as units of `currency` per 1 unit of snapshot.base
    when base is the project base (Frankfurter-style: base=USD, EUR=0.92 means
    1 USD = 0.92 EUR). For converting native→base: amount_base = amount / rate.
    Same currency returns amount unchanged.
    """
    src = (from_currency or "").upper()
    dst = (to_currency or "").upper()
    if not src or not dst:
        return None
    amt = Decimal(amount)
    if src == dst:
        return int(amt.to_integral_value(rounding=ROUND_HALF_UP))

    base = (snapshot.base or "").upper()
    # Express both in snapshot.base then to dst.
    src_in_base = _to_base(amt, src, snapshot)
    if src_in_base is None:
        return None
    if dst == base:
        return int(src_in_base.to_integral_value(rounding=ROUND_HALF_UP))
    dst_rate = snapshot.rate_to_base(dst)
    if dst_rate is None or dst_rate == 0:
        return None
    # rate is units of dst per 1 base → amount_dst = amount_base * rate
    out = src_in_base * dst_rate
    return int(out.to_integral_value(rounding=ROUND_HALF_UP))


def rate_to_base(currency: str, snapshot: FxSnapshot) -> Decimal | None:
    """Return multiplier: price_base = price_native * rate_to_base."""
    c = (currency or "").upper()
    b = (snapshot.base or "").upper()
    if not c:
        return None
    if c == b:
        return Decimal("1")
    rate = snapshot.rate_to_base(c)
    if rate is None or rate == 0:
        return None
    # Frankfurter: rates[C] = units of C per 1 base → native→base = 1/rate
    return (Decimal("1") / rate).quantize(Decimal("0.00000001"))


def _to_base(amount: Decimal, currency: str, snapshot: FxSnapshot) -> Decimal | None:
    c = currency.upper()
    b = (snapshot.base or "").upper()
    if c == b:
        return amount
    rate = snapshot.rate_to_base(c)
    if rate is None or rate == 0:
        return None
    return amount / rate
