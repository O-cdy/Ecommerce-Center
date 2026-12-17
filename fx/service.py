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
        """Persist raw provider snapshot only (no layered merge into fx_rates)."""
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

    @staticmethod
    def merge_snapshots(
        *layers: FxSnapshot | None,
        base: str = "USD",
    ) -> FxSnapshot:
        """Per-currency merge: earlier layers win. Track currencies filled only by local."""
        base_u = (base or "USD").upper()
        merged: dict[str, Decimal] = {base_u: Decimal("1")}
        owner: dict[str, str] = {base_u: "identity"}
        sources_used: list[str] = []
        as_of = ""
        version_parts: list[str] = []
        frank_keys: set[str] = set()
        for snap in layers:
            if snap is None:
                continue
            src = (snap.source or "").lower() or "unknown"
            if src not in sources_used:
                sources_used.append(src)
            if snap.as_of and not as_of:
                as_of = snap.as_of
            if snap.version:
                version_parts.append(snap.version)
            if src == "frankfurter":
                frank_keys = {k.upper() for k in snap.rates}
                frank_keys.add((snap.base or "USD").upper())
            for cur, rate in snap.rates.items():
                c = cur.upper()
                if c not in merged:
                    merged[c] = Decimal(str(rate))
                    owner[c] = src
        # Preserve manual in source label when it participated in the merge.
        has_manual = any(s.startswith("manual") or s == "manual" for s in sources_used)
        has_frank = "frankfurter" in sources_used
        has_local = any(s == "local" or "local" in s for s in sources_used)
        parts: list[str] = []
        if has_manual:
            parts.append("manual")
        if has_frank and has_local:
            parts.append("frankfurter+fallback")
        elif has_frank:
            parts.append("frankfurter")
        elif has_local:
            parts.append("local")
        elif sources_used:
            parts = list(dict.fromkeys(sources_used))
        source = "+".join(parts) if parts else "local"
        fallback_currencies = sorted(
            c for c, src in owner.items() if c != base_u and src == "local" and ("frankfurter" in sources_used)
        )
        if "frankfurter" in sources_used and frank_keys:
            fallback_currencies = sorted(c for c in merged if c not in frank_keys and c != base_u)
        return FxSnapshot(
            base=base_u,
            as_of=as_of,
            version="+".join(version_parts[:2]) if version_parts else "merged",
            source=source,
            rates=merged,
            fallback_currencies=fallback_currencies,
        )

    def resolve_for_project(self, project_id: str) -> FxSnapshot:
        project = self.repo.get_project(project_id)
        if not project:
            raise ValueError(f"project not found: {project_id}")
        base = (project.get("base_currency") or "USD").upper()
        mode = (project.get("fx_mode") or "system").lower()

        manual = None
        if mode == "manual":
            row = self.repo.get_latest_fx(source="manual", base_currency=base)
            if row:
                manual = self._row_to_snapshot(row)

        frank_row = self.repo.get_latest_fx(source="frankfurter", base_currency=base)
        frank = self._row_to_snapshot(frank_row) if frank_row else None
        local_row = self.repo.get_latest_fx(source="local", base_currency=base)
        local = self._row_to_snapshot(local_row) if local_row else None
        if local is None:
            try:
                local = self.local.fetch(base=base)
            except Exception:
                local = None

        if frank is None and local is None and manual is None:
            self.sync_daily(base=base)
            frank_row = self.repo.get_latest_fx(source="frankfurter", base_currency=base)
            frank = self._row_to_snapshot(frank_row) if frank_row else None
            local_row = self.repo.get_latest_fx(source="local", base_currency=base)
            local = self._row_to_snapshot(local_row) if local_row else None
            if local is None:
                local = self.local.fetch(base=base)

        if mode == "manual" and manual is not None:
            return self.merge_snapshots(manual, frank, local, base=base)
        return self.merge_snapshots(frank, local, base=base)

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
        return self.resolve_for_project(project_id)

    def current_meta(self, project_id: str) -> dict[str, Any]:
        snap = self.resolve_for_project(project_id)
        return {
            "base": snap.base,
            "as_of": snap.as_of,
            "version": snap.version,
            "source": snap.source,
            "fallback_currencies": list(snap.fallback_currencies or []),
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

    def cte_triples(self, snapshot: FxSnapshot) -> list[tuple[str, float | None, float | None]]:
        """(currency, rate_to_base, rate_to_usd) for SQL CTE."""
        triples: list[tuple[str, float | None, float | None]] = []
        for cur in snapshot.rates:
            to_base = rate_to_base(cur, snapshot)
            to_usd = self._rate_to_usd(cur, snapshot)
            triples.append(
                (
                    cur,
                    float(to_base) if to_base is not None else None,
                    float(to_usd) if to_usd is not None else None,
                )
            )
        if not any(t[0] == snapshot.base for t in triples):
            to_usd = self._rate_to_usd(snapshot.base, snapshot)
            triples.append(
                (
                    snapshot.base,
                    1.0,
                    float(to_usd) if to_usd is not None else (1.0 if snapshot.base == "USD" else None),
                )
            )
        return triples

    def cte_pairs(self, snapshot: FxSnapshot) -> list[tuple[str, float]]:
        return [(c, r) for c, r, _ in self.cte_triples(snapshot) if r is not None]

    @staticmethod
    def _rate_to_usd(currency: str, snap: FxSnapshot) -> Decimal | None:
        c = (currency or "").upper()
        if not c:
            return None
        if snap.base == "USD":
            return rate_to_base(c, snap)
        to_base = rate_to_base(c, snap)
        if to_base is None:
            return None
        usd_units_per_base = snap.rate_to_base("USD")
        if usd_units_per_base is None or usd_units_per_base == 0:
            return None
        return to_base * usd_units_per_base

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
