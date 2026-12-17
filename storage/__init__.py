"""Storage layer: SQLite WAL + Repository. Only this package may touch sqlite3."""

from .db import connect, init_db
from .raw_store import purge_raw, read_json_gz, write_json_gz
from .repository import Repository

__all__ = [
    "connect",
    "init_db",
    "Repository",
    "write_json_gz",
    "read_json_gz",
    "purge_raw",
]
