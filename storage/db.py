from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

_COLUMN_MIGRATIONS: list[tuple[str, str, str]] = [
    ("products", "first_seen_at", "TEXT"),
    ("variants", "first_seen_at", "TEXT"),
    ("variant_daily", "compare_at_price", "INTEGER"),
    ("variant_events", "prev_price", "INTEGER"),
    ("sites", "probe_method", "TEXT"),
    ("jobs", "products_seen", "INTEGER"),
    ("jobs", "variants_seen", "INTEGER"),
    ("jobs", "progress_json", "TEXT"),
    ("variant_latest", "prev_price", "INTEGER"),
    ("variant_latest", "prev_business_date", "TEXT"),
    ("variant_latest", "delta_native", "INTEGER"),
]


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI runs sync deps in a threadpool and may
    # finalize the Depends generator on a different thread than the handler.
    conn = sqlite3.connect(
        str(path), timeout=30.0, isolation_level=None, check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def _existing_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r["name"] for r in rows}


def migrate_schema(conn: sqlite3.Connection) -> None:
    for table, column, col_type in _COLUMN_MIGRATIONS:
        cols = _existing_columns(conn, table)
        if cols and column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
    # Indexes are idempotent via IF NOT EXISTS in schema.sql; re-run key ones for old DBs.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_events_variant_captured ON variant_events(variant_id, captured_at)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_variants_product ON variants(product_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_daily_variant_cur_date ON variant_daily(variant_id, currency, business_date)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_latest_variant ON variant_latest(variant_id)"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_variants_project ON variants(project_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_variants_project_sku ON variants(project_id, sku)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_latest_project_captured ON variant_latest(project_id, captured_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_latest_project_delta ON variant_latest(project_id, delta_native)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_events_project_captured ON variant_events(project_id, captured_at DESC)"
    )


def init_db(conn: sqlite3.Connection) -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(sql)
    migrate_schema(conn)
