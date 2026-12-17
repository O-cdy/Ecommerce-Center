from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from fx.convert import convert_amount, rate_to_base
from fx.providers.frankfurter import FrankfurterProvider
from fx.providers.local_fallback import LocalFallbackProvider
from fx.service import FxService
from fx.types import FxSnapshot
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = Path(__file__).parent / "fixtures" / "fx" / "frankfurter_latest.json"


def _snap(**rates) -> FxSnapshot:
    base_rates = {"USD": Decimal("1"), **{k: Decimal(str(v)) for k, v in rates.items()}}
    return FxSnapshot(base="USD", as_of="2026-12-16", version="t", source="test", rates=base_rates)


def test_same_currency_identity():
    snap = _snap(EUR="0.92")
    assert convert_amount(1999, from_currency="USD", to_currency="USD", snapshot=snap) == 1999


def test_triangular_eur_to_usd():
    snap = _snap(EUR="0.92")
    # 92 EUR cents → ~100 USD cents (92 / 0.92)
    out = convert_amount(92, from_currency="EUR", to_currency="USD", snapshot=snap)
    assert out == 100


def test_rate_to_base_jpy():
    snap = _snap(JPY="154.2")
    r = rate_to_base("JPY", snap)
    assert r is not None
    # 15420 JPY minor (=154.20 major if yen has no minor; we treat as integer units)
    # price_base = price * (1/154.2)
    assert abs(float(r) - (1 / 154.2)) < 1e-8


def test_frankfurter_fixture_opener():
    raw = FIXTURE.read_bytes()

    def opener(url, timeout):
        assert "from=USD" in url
        return raw

    snap = FrankfurterProvider(opener=opener).fetch("USD")
    assert snap.source == "frankfurter"
    assert snap.as_of == "2026-12-16"
    assert snap.rates["EUR"] == Decimal("0.92")


def test_frankfurter_failure_falls_back_to_local(tmp_path):
    def boom(url, timeout):
        raise RuntimeError("network down")

    conn = connect(tmp_path / "t.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1")
    svc = FxService(repo, frankfurter=FrankfurterProvider(opener=boom))
    snap = svc.sync_daily("USD")
    assert snap.source == "local"
    assert "JPY" in snap.rates
    conn.close()


def test_manual_overrides_system(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", fx_mode="system")
    svc = FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes()))
    svc.sync_daily("USD")
    manual = svc.put_manual("p1", {"EUR": "0.5", "JPY": "100"}, as_of="2026-12-17")
    assert "manual" in manual.source
    proj = repo.get_project("p1")
    assert proj["fx_mode"] == "manual"
    resolved = svc.resolve_for_project("p1")
    assert resolved.rates["EUR"] == Decimal("0.5")
    conn.close()


def test_local_provider_loads_bundled_file():
    snap = LocalFallbackProvider().fetch("USD")
    assert snap.source == "local"
    assert snap.rates["CNY"] > 0
    assert "CLP" in snap.rates
    assert "NGN" in snap.rates
    assert "SAR" in snap.rates


def test_resolve_merges_frankfurter_with_local_fallback(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", fx_mode="system")
    svc = FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes()))
    svc.sync_daily("USD")
    # Raw frankfurter row must NOT contain CLP
    raw = repo.get_latest_fx(source="frankfurter")
    assert raw is not None
    raw_rates = __import__("json").loads(raw["rates_json"])
    assert "CLP" not in raw_rates
    resolved = svc.resolve_for_project("p1")
    assert "CLP" in resolved.rates
    assert "NGN" in resolved.rates
    assert "SAR" in resolved.rates
    assert "fallback" in resolved.source
    assert "CLP" in (resolved.fallback_currencies or [])
    conn.close()
