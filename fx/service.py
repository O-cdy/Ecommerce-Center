from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from fx.convert import convert_amount, rate_to_base
from fx.providers.frankfurter import FrankfurterProvider
from fx.providers.local_fallback import LocalFallbackProvider
from fx.types import FxQuote, FxSnapshot
from storage.repository import Repository


class FxService:
    def __init__(
        self,
        repo: Repository,
        *,
        frankfurter: FrankfurterProvider | None = None,
        local: LocalFallbackProvider | None = None,
    ):
        self.repo = repo
        self.frankfurter = frankfurter or FrankfurterProvider()
        self.local = local or LocalFallbackProvider()

    def sync_daily(self, base: str = "USD") -> FxSnapshot:
        try:
            snap = self.frankfurter.fetch(base=base)
        except Exception:
            snap = self.local.fetch(base=base)
        self.repo.insert_fx_snapshot(
            version=snap.version,
            base_currency=snap.base,
            rates={k: str(v) for k, v in snap.rates.items()},
            source=snap.source,
            as_of_date=snap.as_of or None,
        )
        return snap

    def resolve_for_project(self, project_id: str) -> FxSnapshot:
        project = self.repo.get_project(project_id)
        if not project:
            raise ValueError(f"project not found: {project_id}")
        base = (project.get("base_currency") or "USD").upper()
        mode = (project.get("fx_mode") or "system").lower()
        if mode == "manual":
            row = self.repo.get_latest_fx(source="manual", base_currency=base)
            if row:
                return self._row_to_snapshot(row)
        row = self.repo.get_latest_fx(source="frankfurter", base_currency=base)
        if row:
            return self._row_to_snapshot(row)
        row = self.repo.get_latest_fx(source="local", base_currency=base)
        if row:
            return self._row_to_snapshot(row)
        # cold start: sync then resolve
        self.sync_daily(base=base)
        row = self.repo.get_latest_fx(base_currency=base)
        if not row:
            snap = self.local.fetch(base=base)
            self.repo.insert_fx_snapshot(
                version=snap.version,
                base_currency=snap.base,
                rates={k: str(v) for k, v in snap.rates.items()},
                source=snap.source,
                as_of_date=snap.as_of or None,
            )
            return snap
        return self._row_to_snapshot(row)

    def put_manual(self, project_id: str, rates: dict[str, Any], *, as_of: str | None = None) -> FxSnapshot:
        project = self.repo.get_project(project_id)
        if not project:
            raise ValueError(f"project not found: {project_id}")
        base = (project.get("base_currency") or "USD").upper()
        parsed = {str(k).upper(): Decimal(str(v)) for k, v in rates.items()}
        parsed[base] = Decimal("1")
        as_of_s = as_of or ""
        version = f"manual-{as_of_s or 'adhoc'}"
        snap = FxSnapshot(base=base, as_of=as_of_s, version=version, source="manual", rates=parsed)
        self.repo.insert_fx_snapshot(
            version=snap.version,
            base_currency=snap.base,
            rates={k: str(v) for k, v in snap.rates.items()},
            source="manual",
            as_of_date=as_of_s or None,
        )
        if (project.get("fx_mode") or "").lower() != "manual":
            self.repo.update_project(project_id, fx_mode="manual")
        return snap

    def current_meta(self, project_id: str) -> dict[str, Any]:
        snap = self.resolve_for_project(project_id)
        return {
            "base": snap.base,
            "as_of": snap.as_of,
            "version": snap.version,
            "source": snap.source,
            "rates": {k: float(v) for k, v in snap.rates.items()},
        }

    def quote(self, project_id: str, currency: str) -> FxQuote | None:
        snap = self.resolve_for_project(project_id)
        r = rate_to_base(currency, snap)
        if r is None:
            return None
        return FxQuote(
            base=snap.base,
            currency=currency.upper(),
            rate=r,
            as_of=snap.as_of,
            version=snap.version,
            source=snap.source,
        )

    def convert(self, project_id: str, amount: int, from_currency: str, to_currency: str | None = None) -> int | None:
        snap = self.resolve_for_project(project_id)
        dst = to_currency or snap.base
        return convert_amount(amount, from_currency=from_currency, to_currency=dst, snapshot=snap)

    def cte_pairs(self, snapshot: FxSnapshot) -> list[tuple[str, float]]:
        """(currency, rate_to_base multiplier) for SQL CTE."""
        pairs: list[tuple[str, float]] = []
        for cur in snapshot.rates:
            mult = rate_to_base(cur, snapshot)
            if mult is not None:
                pairs.append((cur, float(mult)))
        if not any(p[0] == snapshot.base for p in pairs):
            pairs.append((snapshot.base, 1.0))
        return pairs

    @staticmethod
    def _row_to_snapshot(row: dict[str, Any]) -> FxSnapshot:
        rates_raw = row.get("rates_json")
        if isinstance(rates_raw, str):
            rates_dict = json.loads(rates_raw)
        else:
            rates_dict = rates_raw or {}
        rates = {str(k).upper(): Decimal(str(v)) for k, v in rates_dict.items()}
        base = str(row.get("base_currency") or "USD").upper()
        rates.setdefault(base, Decimal("1"))
        return FxSnapshot(
            base=base,
            as_of=str(row.get("as_of_date") or ""),
            version=str(row.get("version") or ""),
            source=str(row.get("source") or ""),
            rates=rates,
        )
