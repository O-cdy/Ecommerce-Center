from __future__ import annotations

from collections.abc import Generator

from app.paths import ensure_data_dirs, get_db_path
from storage.db import connect
from storage.repository import Repository


def get_repo() -> Generator[Repository, None, None]:
    """Per-request connection; init_db runs once in app lifespan, not here."""
    ensure_data_dirs()
    conn = connect(get_db_path())
    try:
        yield Repository(conn)
    finally:
        conn.close()
