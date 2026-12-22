from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from analytics.filters import QueryFilter
from analytics.policy import PricingPolicy
from analytics.query import BoardQueryService
from fx.convert import convert_amount
from fx.providers.frankfurter import FrankfurterProvider
from fx.service import FxService
from models import PageBatch, VariantPriceFact
from storage.db import connect, init_db
from storage.repository import Repository

FIXTURE = Path(__file__).parent / "fixtures" / "fx" / "frankfurter_latest.json"
NOW = "2026-12-16T12:00:00Z"


def _fact(**kw) -> VariantPriceFact:
    base = dict(
        vendor="Anker",
        product_type="",
        tags=[],
        featured_image=None,
        option_values={},
        compare_at_price=None,
        available=True,
        currency="USD",
        captured_at=NOW,
        raw_payload_path="/tmp/x.json",
    )
    base.update(kw)
    return VariantPriceFact(**base)


def _seed(tmp_path):
    conn = connect(tmp_path / "a.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "P1", base_currency="USD", fx_mode="system")
    sid_us = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Anker",
        base_url="https://us.example.com",
        currency="USD",
        enabled=True,
        probe_status="pass",
    )
    sid_jp = repo.upsert_site(
        site_id=None,
        project_id="p1",
        brand="Anker",
        base_url="https://jp.example.com",
        currency="JPY",
        enabled=True,
        probe_status="pass",
    )
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")

    # prior day for delta
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid_us,
        business_date="2026-12-15",
        batch=PageBatch(
            page=1,
            facts=[
                _fact(
                    handle="normal",
                    title="Normal",
                    variant_id="1",
                    sku="SKU-1",
                    source_url="https://us.example.com/products/normal",
                    price=2499,
                    compare_at_price=2999,
                )
            ],
        ),
    )
    facts_us = [
        _fact(
            handle="normal",
            title="Normal",
            variant_id="1",
            sku="SKU-1",
            source_url="https://us.example.com/products/normal",
            price=1999,
            compare_at_price=2999,
        ),
        _fact(
            handle="placeholder",
            title="Placeholder",
            variant_id="2",
            sku="SKU-2",
            source_url="https://us.example.com/products/ph",
            price=999999999,
        ),
        _fact(
            handle="zero",
            title="Zero",
            variant_id="3",
            sku="SKU-3",
            source_url="https://us.example.com/products/z",
            price=0,
            compare_at_price=100,
            available=False,
        ),
        _fact(
            handle="invert",
            title="Invert",
            variant_id="4",
            sku="SKU-4",
            source_url="https://us.example.com/products/inv",
            price=5000,
            compare_at_price=4000,
        ),
    ]
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid_us,
        business_date="2026-12-16",
        batch=PageBatch(page=1, facts=facts_us),
    )
    repo.apply_page_batch(
        project_id="p1",
        site_id=sid_jp,
        business_date="2026-12-16",
        batch=PageBatch(
            page=1,
            facts=[
                _fact(
                    handle="jp-host",
                    title="JP Host",
                    variant_id="10",
                    sku="SKU-1",
                    source_url="https://jp.example.com/products/jp-host",
                    price=154200,
                    currency="JPY",
                )
            ],
        ),
    )
    return conn, repo, sid_us, sid_jp


def test_pricing_policy_placeholder_and_promo():
    p = PricingPolicy()
    # Legitimate retail all-nines-looking minor units must NOT be placeholder
    assert p.anomaly_flags(price=999, currency="USD", rate_to_usd=Decimal("1")) == []  # $9.99
    assert p.anomaly_flags(price=9999, currency="USD", rate_to_usd=Decimal("1")) == []  # $99.99
    assert p.anomaly_flags(price=99999, currency="USD", rate_to_usd=Decimal("1")) == []  # $999.99
    assert p.anomaly_flags(price=999999, currency="USD", rate_to_usd=Decimal("1")) == []  # $9,999.99
    r = Decimal("1") / Decimal("154.2")
    assert p.anomaly_flags(price=50000000, currency="JPY", rate_to_usd=r) == []  # ¥500,000
    # Missing FX: safe degrade — not placeholder
    assert p.anomaly_flags(price=999999, currency="XYZ", rate_to_usd=None) == []
    # True anomalies
    assert "placeholder_price" in p.anomaly_flags(price=999999999, currency="USD", rate_to_usd=Decimal("1"))
    assert "zero_or_negative" in p.anomaly_flags(price=0, currency="USD", rate_to_usd=Decimal("1"))
    assert p.anomaly_flags(price=154200, currency="JPY", rate_to_usd=r) == []
    assert p.is_valid_promo(price=1999, compare_at=2999) is True
    assert p.is_valid_promo(price=5000, compare_at=4000) is False


def test_sort_anomalies_always_sink_and_stable(tmp_path):
    conn, repo, *_ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    asc = svc.skus("p1", QueryFilter(days=30, sort="price", order="asc", limit=50))
    desc = svc.skus("p1", QueryFilter(days=30, sort="price", order="desc", limit=50))
    # Anomaly / null price_base rows always after valid ones
    def first_anomaly_idx(skus):
        for i, s in enumerate(skus):
            if s.get("anomaly_flags") or s.get("price_base") is None:
                return i
        return len(skus)

    ai = first_anomaly_idx(asc["skus"])
    assert all(not (s.get("anomaly_flags") or s.get("price_base") is None) for s in asc["skus"][:ai])
    assert all(s.get("anomaly_flags") or s.get("price_base") is None for s in asc["skus"][ai:])
    di = first_anomaly_idx(desc["skus"])
    assert all(not (s.get("anomaly_flags") or s.get("price_base") is None) for s in desc["skus"][:di])
    # Stable tie-break: same price_base order by variant_id
    normals = [s for s in asc["skus"] if not s.get("anomaly_flags") and s.get("price_base") is not None]
    for i in range(len(normals) - 1):
        a, b = normals[i], normals[i + 1]
        if a["price_base"] == b["price_base"]:
            assert a["variant_id"] <= b["variant_id"]
    conn.close()


def test_overview_excludes_anomaly_and_disjunctive(tmp_path):
    conn, repo, *_ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    ov = svc.overview("p1", QueryFilter(days=30))
    assert ov["excluded_anomaly_count"] >= 1
    assert ov["kpi"]["promo"] >= 1
    assert "updated_at" in ov
    sk = svc.skus("p1", QueryFilter(days=30, kpi="down"))
    ov2 = svc.overview("p1", QueryFilter(days=30))
    assert ov2["kpi"]["promo"] == ov["kpi"]["promo"]
    assert isinstance(sk["total"], int)
    conn.close()


def test_overview_updated_at_prefers_finished_job(tmp_path):
    conn, repo, *_ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    conn.execute(
        "UPDATE variant_latest SET captured_at=? WHERE project_id=?",
        ("2026-12-01T00:00:00Z", "p1"),
    )
    conn.commit()
    only_cap = svc.overview("p1", QueryFilter(days=30))
    assert only_cap["updated_at"] == "2026-12-01T00:00:00Z"
    conn.execute(
        """
        INSERT INTO jobs(
          id, project_id, data_type, status, reason, scope_json,
          created_at, updated_at, started_at, finished_at, products_seen, variants_seen, progress_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "job-ok",
            "p1",
            "catalog",
            "成功",
            None,
            "{}",
            "2026-12-10T00:00:00Z",
            "2026-12-10T01:00:00Z",
            "2026-12-10T00:00:00Z",
            "2026-12-10T01:00:00Z",
            1,
            1,
            "{}",
        ),
    )
    conn.commit()
    with_job = svc.overview("p1", QueryFilter(days=30))
    assert with_job["updated_at"] == "2026-12-10T01:00:00Z"
    conn.execute("DELETE FROM jobs WHERE id=?", ("job-ok",))
    conn.execute("DELETE FROM variant_latest WHERE project_id=?", ("p1",))
    conn.commit()
    blank = svc.overview("p1", QueryFilter(days=30))
    assert blank["updated_at"] is None
    conn.close()


def test_delta_native_ignores_fx(tmp_path):
    conn, repo, *_ = _seed(tmp_path)
    svc = BoardQueryService(repo)
    sk = svc.skus("p1", QueryFilter(days=30, q="Normal"))
    row = next(r for r in sk["skus"] if r["title"] == "Normal")
    assert row["delta_native"] == -500
    conn.close()


def test_cte_price_base_matches_convert(tmp_path):
    conn, repo, *_ = _seed(tmp_path)
    snap = FxService(repo).resolve_for_project("p1")
    svc = BoardQueryService(repo)
    sk = svc.skus("p1", QueryFilter(days=30, q="JP Host"))
    row = sk["skus"][0]
    expected = convert_amount(154200, from_currency="JPY", to_currency="USD", snapshot=snap)
    assert row["price_base"] is not None
    assert abs(row["price_base"] - float(expected)) <= 1.0
    conn.close()


def test_placeholder_uses_rate_to_usd_when_base_jpy(tmp_path):
    """Switching base_currency=JPY must not mis-kill / mis-pass USD placeholders."""
    conn, repo, *_ = _seed(tmp_path)
    repo.update_project("p1", base_currency="JPY")
    # Re-sync so frankfurter base=JPY exists if provider supports; else resolve still works via USD snap + convert
    FxService(repo, frankfurter=FrankfurterProvider(opener=lambda u, t: FIXTURE.read_bytes())).sync_daily("USD")
    svc = BoardQueryService(repo)
    sk = svc.skus("p1", QueryFilter(days=30, q="Placeholder"))
    assert sk["skus"], "placeholder row missing"
    row = sk["skus"][0]
    assert "placeholder_price" in (row.get("anomaly_flags") or [])
    # Normal USD retail must survive under JPY base
    sk2 = svc.skus("p1", QueryFilter(days=30, q="Normal"))
    normal = sk2["skus"][0]
    assert not normal.get("anomaly_flags")
    conn.close()


def test_jobs_seen_migration(tmp_path):
    db = tmp_path / "old.sqlite3"
    conn = connect(db)
    conn.executescript(
        """
        CREATE TABLE jobs (
          id TEXT PRIMARY KEY, project_id TEXT, data_type TEXT NOT NULL,
          status TEXT NOT NULL, reason TEXT, scope_json TEXT,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          started_at TEXT, finished_at TEXT
        );
        """
    )
    init_db(conn)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    assert "products_seen" in cols
    assert "variants_seen" in cols
    repo = Repository(conn)
    jid = repo.create_job(project_id="p", data_type="price", status="queued")
    repo.update_job(jid, status="成功", finished=True, products_seen=3, variants_seen=5)
    row = repo.list_jobs()[0]
    assert row["products_seen"] == 3
    assert row["variants_seen"] == 5
    conn.close()
