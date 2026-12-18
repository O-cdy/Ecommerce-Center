from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from models import PageBatch, VariantPriceFact


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _id() -> str:
    return uuid.uuid4().hex


class Repository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def upsert_project(self, project_id: str, name: str, *, enabled: bool = True, base_currency: str = "USD", fx_mode: str = "system") -> None:
        now = _utc_now()
        self.conn.execute(
            """
            INSERT INTO projects(id, name, enabled, base_currency, fx_mode, created_at, updated_at)
            VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
              name=excluded.name,
              enabled=excluded.enabled,
              base_currency=excluded.base_currency,
              fx_mode=excluded.fx_mode,
              updated_at=excluded.updated_at
            """,
            (project_id, name, 1 if enabled else 0, base_currency, fx_mode, now, now),
        )

    def list_projects(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM projects ORDER BY name").fetchall()
        return [dict(r) for r in rows]

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        return dict(row) if row else None

    def update_project(
        self,
        project_id: str,
        *,
        name: str | None = None,
        enabled: bool | None = None,
        base_currency: str | None = None,
        fx_mode: str | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_project(project_id)
        if not cur:
            return None
        now = _utc_now()
        self.conn.execute(
            """
            UPDATE projects SET
              name=?,
              enabled=?,
              base_currency=?,
              fx_mode=?,
              updated_at=?
            WHERE id=?
            """,
            (
                name if name is not None else cur["name"],
                (1 if enabled else 0) if enabled is not None else cur["enabled"],
                base_currency if base_currency is not None else cur["base_currency"],
                fx_mode if fx_mode is not None else cur["fx_mode"],
                now,
                project_id,
            ),
        )
        return self.get_project(project_id)

    def insert_fx_snapshot(
        self,
        *,
        version: str,
        base_currency: str,
        rates: dict[str, Any],
        source: str,
        as_of_date: str | None = None,
    ) -> int:
        now = _utc_now()
        cur = self.conn.execute(
            """
            INSERT INTO fx_rates(version, base_currency, rates_json, source, as_of_date, created_at)
            VALUES(?,?,?,?,?,?)
            """,
            (
                version,
                base_currency.upper(),
                json.dumps(rates, ensure_ascii=False),
                source,
                as_of_date,
                now,
            ),
        )
        return int(cur.lastrowid)

    def get_latest_fx(
        self,
        *,
        source: str | None = None,
        base_currency: str | None = None,
    ) -> dict[str, Any] | None:
        clauses = ["1=1"]
        args: list[Any] = []
        if source:
            clauses.append("source=?")
            args.append(source)
        if base_currency:
            clauses.append("base_currency=?")
            args.append(base_currency.upper())
        sql = f"SELECT * FROM fx_rates WHERE {' AND '.join(clauses)} ORDER BY created_at DESC, id DESC LIMIT 1"
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def list_fx_snapshots(self, *, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM fx_rates ORDER BY created_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def upsert_site(
        self,
        *,
        site_id: str | None,
        project_id: str,
        brand: str,
        base_url: str,
        region: str | None = None,
        form: str | None = None,
        currency: str | None = None,
        enabled: bool = False,
        is_shopify: bool | None = None,
        collect_mode: str | None = None,
        probe_status: str | None = None,
        probe_ratio: str | None = None,
        probe_reason: str | None = None,
        probe_method: str | None = None,
    ) -> str:
        now = _utc_now()
        sid = site_id or _id()
        existing = self.conn.execute(
            "SELECT id FROM sites WHERE project_id=? AND base_url=?",
            (project_id, base_url),
        ).fetchone()
        if existing:
            sid = existing["id"]
            prev = self.get_site(sid) or {}
            # Idempotent URL upsert (site_id is None): preserve enabled and meta when omitted.
            # Explicit patch (site_id provided) may change enabled/region/currency/form.
            if site_id is None:
                enabled_flag = 1 if prev.get("enabled") else 0
                region_v = region if region is not None else prev.get("region")
                currency_v = currency if currency is not None else prev.get("currency")
                form_v = form if form is not None else (prev.get("form") or "独立域")
                brand_v = brand if brand else (prev.get("brand") or brand)
            else:
                enabled_flag = 1 if enabled else 0
                region_v = region
                currency_v = currency
                form_v = form if form is not None else (prev.get("form") or "独立域")
                brand_v = brand
            self.conn.execute(
                """
                UPDATE sites SET brand=?, region=?, form=?, currency=?, enabled=?,
                  is_shopify=COALESCE(?, is_shopify),
                  collect_mode=COALESCE(?, collect_mode),
                  probe_status=COALESCE(?, probe_status),
                  probe_ratio=COALESCE(?, probe_ratio),
                  probe_reason=COALESCE(?, probe_reason),
                  probe_method=COALESCE(?, probe_method),
                  updated_at=?
                WHERE id=?
                """,
                (
                    brand_v,
                    region_v,
                    form_v,
                    currency_v,
                    enabled_flag,
                    None if is_shopify is None else (1 if is_shopify else 0),
                    collect_mode,
                    probe_status,
                    probe_ratio,
                    probe_reason,
                    probe_method,
                    now,
                    sid,
                ),
            )
            return sid
        form_ins = form
        if form_ins is None:
            from discovery.root_domain import classify_site_url

            meta = classify_site_url(base_url)
            form_ins = (meta.form if meta else None) or "独立域"
        self.conn.execute(
            """
            INSERT INTO sites(
              id, project_id, brand, region, base_url, form, currency, enabled,
              is_shopify, collect_mode, probe_status, probe_ratio, probe_reason, probe_method,
              created_at, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                sid,
                project_id,
                brand,
                region,
                base_url,
                form_ins,
                currency,
                1 if enabled else 0,
                None if is_shopify is None else (1 if is_shopify else 0),
                collect_mode,
                probe_status,
                probe_ratio,
                probe_reason,
                probe_method,
                now,
                now,
            ),
        )
        return sid

    def list_sites(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT s.*,
              (SELECT COUNT(*) FROM variants v WHERE v.site_id = s.id) AS variant_count
            FROM sites s
            WHERE s.project_id=?
            ORDER BY s.brand, s.region
            """,
            (project_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_site(self, site_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM sites WHERE id=?", (site_id,)).fetchone()
        return dict(row) if row else None

    def delete_site(self, site_id: str) -> bool:
        """FK-safe site removal: child tables first, then sites."""
        site = self.get_site(site_id)
        if not site:
            return False
        # Order matters under PRAGMA foreign_keys=ON.
        self.conn.execute("DELETE FROM variant_daily WHERE site_id=?", (site_id,))
        self.conn.execute("DELETE FROM variant_events WHERE site_id=?", (site_id,))
        self.conn.execute("DELETE FROM variant_latest WHERE site_id=?", (site_id,))
        self.conn.execute("DELETE FROM variants WHERE site_id=?", (site_id,))
        self.conn.execute("DELETE FROM products WHERE site_id=?", (site_id,))
        self.conn.execute("DELETE FROM sites WHERE id=?", (site_id,))
        return True

    def update_site_probe(
        self,
        site_id: str,
        *,
        is_shopify: bool,
        collect_mode: str | None,
        probe_status: str,
        probe_ratio: str,
        probe_reason: str | None,
        enabled: bool,
        currency: str | None = None,
        probe_method: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            UPDATE sites SET is_shopify=?, collect_mode=?, probe_status=?, probe_ratio=?,
              probe_reason=?, probe_method=?, enabled=?, currency=COALESCE(?, currency), updated_at=?
            WHERE id=?
            """,
            (
                1 if is_shopify else 0,
                collect_mode,
                probe_status,
                probe_ratio,
                probe_reason,
                probe_method,
                1 if enabled else 0,
                currency,
                _utc_now(),
                site_id,
            ),
        )

    def create_job(
        self,
        *,
        job_id: str | None = None,
        project_id: str | None,
        data_type: str,
        status: str = "queued",
        scope: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> str:
        jid = job_id or _id()
        now = _utc_now()
        self.conn.execute(
            """
            INSERT INTO jobs(id, project_id, data_type, status, reason, scope_json, created_at, updated_at)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (jid, project_id, data_type, status, reason, json.dumps(scope or {}, ensure_ascii=False), now, now),
        )
        return jid

    def update_job(
        self,
        job_id: str,
        *,
        status: str,
        reason: str | None = None,
        started: bool = False,
        finished: bool = False,
        products_seen: int | None = None,
        variants_seen: int | None = None,
    ) -> None:
        now = _utc_now()
        fields = ["status=?", "updated_at=?"]
        args: list[Any] = [status, now]
        if reason is not None:
            fields.append("reason=?")
            args.append(reason)
        if started:
            fields.append("started_at=?")
            args.append(now)
        if finished:
            fields.append("finished_at=?")
            args.append(now)
        if products_seen is not None:
            fields.append("products_seen=?")
            args.append(int(products_seen))
        if variants_seen is not None:
            fields.append("variants_seen=?")
            args.append(int(variants_seen))
        # progress_json via kwargs extension — accepted through update_job_progress
        args.append(job_id)
        self.conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id=?", args)

    def update_job_progress(self, job_id: str, progress: dict[str, Any]) -> None:
        now = _utc_now()
        self.conn.execute(
            "UPDATE jobs SET progress_json=?, updated_at=? WHERE id=?",
            (json.dumps(progress, ensure_ascii=False), now, job_id),
        )

    def claim_next_job(self) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1"
        ).fetchone()
        if not row:
            return None
        self.update_job(row["id"], status="running", started=True)
        return dict(self.conn.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())

    def list_jobs(self, project_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        if project_id:
            rows = self.conn.execute(
                "SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def apply_price_facts(
        self,
        *,
        project_id: str,
        site_id: str,
        business_date: str,
        facts: Iterable[VariantPriceFact],
    ) -> dict[str, int]:
        """One short transaction: upsert product/variant/latest/daily; append events only on change."""
        inserted_events = 0
        upserted = 0
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            for fact in facts:
                product_id, variant_id, prev = self._ensure_product_variant(project_id, site_id, fact)
                prev_compare = None if prev is None or prev["compare_at_price"] is None else int(prev["compare_at_price"])
                fact_compare = None if fact.compare_at_price is None else int(fact.compare_at_price)
                changed = (
                    prev is None
                    or int(prev["price"]) != int(fact.price)
                    or prev_compare != fact_compare
                    or bool(prev["available"]) != bool(fact.available)
                )
                self.conn.execute(
                    """
                    INSERT INTO variant_latest(
                      variant_id, project_id, site_id, price, compare_at_price, available,
                      currency, captured_at, raw_payload_path, source_url
                    ) VALUES(?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(variant_id) DO UPDATE SET
                      price=excluded.price,
                      compare_at_price=excluded.compare_at_price,
                      available=excluded.available,
                      currency=excluded.currency,
                      captured_at=excluded.captured_at,
                      raw_payload_path=excluded.raw_payload_path,
                      source_url=excluded.source_url
                    """,
                    (
                        variant_id,
                        project_id,
                        site_id,
                        fact.price,
                        fact.compare_at_price,
                        1 if fact.available else 0,
                        fact.currency,
                        fact.captured_at,
                        fact.raw_payload_path,
                        fact.source_url,
                    ),
                )
                if changed:
                    event_type = self._event_type(prev, fact)
                    prev_price = None if prev is None else prev["price"]
                    self.conn.execute(
                        """
                        INSERT INTO variant_events(
                          variant_id, project_id, site_id, event_type, price, prev_price, compare_at_price,
                          available, currency, captured_at, raw_payload_path, detail
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                        """,
                        (
                            variant_id,
                            project_id,
                            site_id,
                            event_type,
                            fact.price,
                            prev_price,
                            fact.compare_at_price,
                            1 if fact.available else 0,
                            fact.currency,
                            fact.captured_at,
                            fact.raw_payload_path,
                            self._event_detail(prev, fact),
                        ),
                    )
                    inserted_events += 1
                self._upsert_daily(variant_id, project_id, site_id, business_date, fact)
                self._refresh_latest_prev(
                    variant_id,
                    business_date=business_date,
                    currency=fact.currency,
                    price=fact.price,
                )
                upserted += 1
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        try:
            from analytics.cache import invalidate

            invalidate(project_id)
        except Exception:
            pass
        return {"upserted": upserted, "events": inserted_events}

    def apply_page_batch(self, *, project_id: str, site_id: str, business_date: str, batch: PageBatch) -> dict[str, int]:
        return self.apply_price_facts(
            project_id=project_id,
            site_id=site_id,
            business_date=business_date,
            facts=batch.facts,
        )

    def list_latest_skus(
        self,
        project_id: str,
        site_id: str | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        sql = """
          SELECT v.id AS variant_id, v.sku, v.ever_available, v.source_variant_id,
                 p.handle, p.title, p.vendor, p.product_type, p.featured_image, p.tags,
                 s.brand, s.region, s.base_url, s.id AS site_id,
                 l.price, l.compare_at_price, l.available, l.currency, l.captured_at, l.source_url
          FROM variant_latest l
          JOIN variants v ON v.id = l.variant_id
          JOIN products p ON p.id = v.product_id
          JOIN sites s ON s.id = l.site_id
          WHERE l.project_id = ?
        """
        args: list[Any] = [project_id]
        if site_id:
            sql += " AND l.site_id = ?"
            args.append(site_id)
        sql += " ORDER BY p.title, v.sku"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            args.extend([int(limit), int(offset)])
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def count_latest_skus(self, project_id: str, site_id: str | None = None) -> int:
        sql = "SELECT COUNT(*) AS c FROM variant_latest WHERE project_id=?"
        args: list[Any] = [project_id]
        if site_id:
            sql += " AND site_id=?"
            args.append(site_id)
        return int(self.conn.execute(sql, args).fetchone()["c"])

    def disable_unprobed_sites(self, *, brands: list[str] | None = None) -> int:
        """Force pending+disabled for sites that are not probe pass (C7 cleanup)."""
        now = _utc_now()
        if brands:
            placeholders = ",".join("?" for _ in brands)
            site_rows = self.conn.execute(
                f"SELECT id FROM sites WHERE lower(brand) IN ({placeholders}) AND IFNULL(probe_status,'') != 'pass'",
                [b.lower() for b in brands],
            ).fetchall()
        else:
            site_rows = self.conn.execute(
                "SELECT id FROM sites WHERE IFNULL(probe_status,'') != 'pass'"
            ).fetchall()
        site_ids = [r["id"] for r in site_rows]
        if site_ids:
            ph = ",".join("?" for _ in site_ids)
            self.conn.execute(f"DELETE FROM variant_latest WHERE site_id IN ({ph})", site_ids)
            self.conn.execute(f"DELETE FROM variant_events WHERE site_id IN ({ph})", site_ids)
            self.conn.execute(f"DELETE FROM variant_daily WHERE site_id IN ({ph})", site_ids)
            self.conn.execute(
                f"""
                UPDATE sites SET enabled=0, probe_status='pending', probe_ratio='pending',
                  probe_reason=COALESCE(probe_reason, 'cleared: not probe-pass; write blocked'),
                  updated_at=?
                WHERE id IN ({ph})
                """,
                [now, *site_ids],
            )
        return len(site_ids)

    def get_variant_detail(self, project_id: str, variant_id: str) -> dict[str, Any] | None:
        rows = self.list_latest_skus(project_id)
        latest = next((r for r in rows if r["variant_id"] == variant_id), None)
        if not latest:
            return None
        events = self.conn.execute(
            """
            SELECT event_type, price, compare_at_price, available, currency, captured_at, detail
            FROM variant_events WHERE variant_id=? ORDER BY captured_at DESC LIMIT 50
            """,
            (variant_id,),
        ).fetchall()
        daily = self.conn.execute(
            """
            SELECT business_date, min_effective_price, currency, available_any
            FROM variant_daily WHERE variant_id=? ORDER BY business_date DESC LIMIT 90
            """,
            (variant_id,),
        ).fetchall()
        return {
            "latest": latest,
            "events": [dict(e) for e in events],
            "daily": [dict(d) for d in daily],
        }

    def count_table(self, table: str) -> int:
        return int(self.conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"])

    def _ensure_product_variant(
        self, project_id: str, site_id: str, fact: VariantPriceFact
    ) -> tuple[str, str, dict[str, Any] | None]:
        now = _utc_now()
        prod = self.conn.execute(
            "SELECT id FROM products WHERE site_id=? AND handle=?",
            (site_id, fact.handle),
        ).fetchone()
        if prod:
            product_id = prod["id"]
            self.conn.execute(
                """
                UPDATE products SET title=?, vendor=?, product_type=?, tags=?, featured_image=?,
                  source_url=?, first_seen_at=COALESCE(first_seen_at, ?), updated_at=? WHERE id=?
                """,
                (
                    fact.title,
                    fact.vendor,
                    fact.product_type,
                    json.dumps(fact.tags or [], ensure_ascii=False),
                    fact.featured_image,
                    fact.source_url,
                    now,
                    now,
                    product_id,
                ),
            )
        else:
            product_id = _id()
            self.conn.execute(
                """
                INSERT INTO products(
                  id, project_id, site_id, handle, title, vendor, product_type, tags,
                  featured_image, source_url, first_seen_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    product_id,
                    project_id,
                    site_id,
                    fact.handle,
                    fact.title,
                    fact.vendor,
                    fact.product_type,
                    json.dumps(fact.tags or [], ensure_ascii=False),
                    fact.featured_image,
                    fact.source_url,
                    now,
                    now,
                ),
            )

        src_vid = str(fact.variant_id)
        var = self.conn.execute(
            "SELECT id, ever_available FROM variants WHERE site_id=? AND source_variant_id=?",
            (site_id, src_vid),
        ).fetchone()
        ever = 1 if fact.available else 0
        if var:
            variant_id = var["id"]
            ever = 1 if (var["ever_available"] or fact.available) else 0
            self.conn.execute(
                """
                UPDATE variants SET sku=?, option_values=?, ever_available=?, product_id=?,
                  first_seen_at=COALESCE(first_seen_at, ?), updated_at=?
                WHERE id=?
                """,
                (
                    fact.sku,
                    json.dumps(fact.option_values or {}, ensure_ascii=False),
                    ever,
                    product_id,
                    now,
                    now,
                    variant_id,
                ),
            )
        else:
            variant_id = _id()
            self.conn.execute(
                """
                INSERT INTO variants(
                  id, project_id, site_id, product_id, source_variant_id, sku, option_values,
                  ever_available, first_seen_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    variant_id,
                    project_id,
                    site_id,
                    product_id,
                    src_vid,
                    fact.sku,
                    json.dumps(fact.option_values or {}, ensure_ascii=False),
                    ever,
                    now,
                    now,
                ),
            )

        prev_row = self.conn.execute(
            "SELECT price, compare_at_price, available FROM variant_latest WHERE variant_id=?",
            (variant_id,),
        ).fetchone()
        prev = dict(prev_row) if prev_row else None
        return product_id, variant_id, prev

    def _refresh_latest_prev(
        self,
        variant_id: str,
        *,
        business_date: str,
        currency: str | None,
        price: int | None,
    ) -> None:
        """Write-time prior daily: strictly earlier business_date, same currency, priced > 0.

        Never copies the previous variant_latest.price (same-day recollect must not use it).
        """
        cur = (currency or "USD").upper() if currency else "USD"
        row = self.conn.execute(
            """
            SELECT min_effective_price, business_date
            FROM variant_daily
            WHERE variant_id=?
              AND UPPER(IFNULL(currency, 'USD'))=?
              AND business_date < ?
              AND min_effective_price IS NOT NULL
              AND min_effective_price > 0
            ORDER BY business_date DESC
            LIMIT 1
            """,
            (variant_id, cur, business_date),
        ).fetchone()
        if row is None or price is None:
            self.conn.execute(
                """
                UPDATE variant_latest
                SET prev_price=NULL, prev_business_date=NULL, delta_native=NULL
                WHERE variant_id=?
                """,
                (variant_id,),
            )
            return
        prev_price = int(row["min_effective_price"])
        delta = int(price) - prev_price
        self.conn.execute(
            """
            UPDATE variant_latest
            SET prev_price=?, prev_business_date=?, delta_native=?
            WHERE variant_id=?
            """,
            (prev_price, row["business_date"], delta, variant_id),
        )

    def _upsert_daily(
        self,
        variant_id: str,
        project_id: str,
        site_id: str,
        business_date: str,
        fact: VariantPriceFact,
    ) -> None:
        now = _utc_now()
        row = self.conn.execute(
            "SELECT min_effective_price, compare_at_price, available_any FROM variant_daily WHERE variant_id=? AND business_date=?",
            (variant_id, business_date),
        ).fetchone()
        # Ignore price <= 0 (customization / placeholder SKUs must not pull daily min down).
        effective = fact.price if (fact.available and fact.price is not None and fact.price > 0) else None
        compare = fact.compare_at_price if (fact.compare_at_price is not None and fact.compare_at_price > 0) else None
        if row is None:
            self.conn.execute(
                """
                INSERT INTO variant_daily(
                  variant_id, project_id, site_id, business_date, min_effective_price,
                  compare_at_price, currency, available_any, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?)
                """,
                (
                    variant_id,
                    project_id,
                    site_id,
                    business_date,
                    effective,
                    compare,
                    fact.currency,
                    1 if fact.available else 0,
                    now,
                ),
            )
            return
        min_price = row["min_effective_price"]
        if effective is not None:
            if min_price is None or effective < min_price:
                min_price = effective
        compare_at = row["compare_at_price"] if "compare_at_price" in row.keys() else None
        if compare is not None:
            compare_at = compare
        available_any = 1 if (row["available_any"] or fact.available) else 0
        self.conn.execute(
            """
            UPDATE variant_daily SET min_effective_price=?, compare_at_price=?, currency=?, available_any=?, updated_at=?
            WHERE variant_id=? AND business_date=?
            """,
            (min_price, compare_at, fact.currency, available_any, now, variant_id, business_date),
        )

    @staticmethod
    def _event_type(prev: dict[str, Any] | None, fact: VariantPriceFact) -> str:
        if prev is None:
            return "新品" if fact.available else "首次入库"
        if bool(prev["available"]) and not fact.available:
            return "下架"
        if (not bool(prev["available"])) and fact.available:
            return "恢复可售"
        if fact.price < prev["price"]:
            return "降价"
        if fact.price > prev["price"]:
            return "涨价"
        return "变更"

    @staticmethod
    def _event_detail(prev: dict[str, Any] | None, fact: VariantPriceFact) -> str:
        if prev is None:
            return f"{fact.price}"
        return f"{prev['price']}→{fact.price}"
