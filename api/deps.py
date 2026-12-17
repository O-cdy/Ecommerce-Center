from __future__ import annotations

from app.paths import get_db_path, ensure_data_dirs
from storage.db import connect, init_db
from storage.repository import Repository


def get_repo() -> Repository:
    ensure_data_dirs()
    conn = connect(get_db_path())
    init_db(conn)
    return Repository(conn)
