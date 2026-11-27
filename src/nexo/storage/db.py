"""SQLite engine helpers shared by the global and workspace databases."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import sqlite_vec
from sqlalchemy import Engine, create_engine, event


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def make_engine(path: Path, *, load_vec: bool = False) -> Engine:
    """Create a SQLite engine with the pragmas NEXO relies on on every connection.

    `load_vec` loads the sqlite-vec extension (workspace databases); loading is
    disabled again right after, so SQL can never load other extensions."""
    engine = create_engine(f"sqlite:///{path}", future=True)

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        if load_vec:
            dbapi_conn.enable_load_extension(True)
            sqlite_vec.load(dbapi_conn)
            dbapi_conn.enable_load_extension(False)
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine
