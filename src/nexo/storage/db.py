"""SQLite engine helpers shared by the global and workspace databases.

All connections go through `sqlcipher3` (SQLCipher, ADR 0017). Without a key it behaves
as plain SQLite; with one (`x'<64 hex>'`, a raw key derived by NEXO) the file is
encrypted. The key is applied before anything else touches the database.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import sqlcipher3
import sqlite_vec
from sqlalchemy import Engine, create_engine, event

KeySource = str | Callable[[], str | None] | None
_RAW_KEY = re.compile(r"^x'[0-9a-f]{64}'$")


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _resolve(key: KeySource) -> str | None:
    value = key() if callable(key) else key
    if value is not None and not _RAW_KEY.fullmatch(value):
        raise ValueError("clave de base de datos no válida")
    return value


def _prepare(conn: sqlcipher3.Connection, key: str | None, load_vec: bool) -> None:
    if key is not None:
        conn.execute(f'PRAGMA key = "{key}"')  # validated format: x'<64 hex>'
    if load_vec:
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)


def connect(path: Path, key: KeySource = None, *, load_vec: bool = False) -> sqlcipher3.Connection:
    """Raw DB-API connection (snapshots, checks, exports)."""
    conn = sqlcipher3.connect(str(path))
    try:
        _prepare(conn, _resolve(key), load_vec)
    except BaseException:
        conn.close()
        raise
    return conn


def make_engine(path: Path, *, load_vec: bool = False, key: KeySource = None) -> Engine:
    """Create an engine with the pragmas NEXO relies on on every connection.

    `load_vec` loads the sqlite-vec extension (workspace databases); loading is
    disabled again right after, so SQL can never load other extensions. `key` may be a
    callable so that a locked NEXO refuses new connections."""
    engine = create_engine(f"sqlite:///{path}", future=True, module=sqlcipher3)

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        _prepare(dbapi_conn, _resolve(key), load_vec)
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


def snapshot(src_path: Path, target: Path, key: KeySource = None) -> Path:
    """Consistent copy of a live database with the online backup API (safe with WAL).
    An encrypted database is copied encrypted with the same key."""
    src = connect(src_path, key)
    dst = connect(target, key)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    target.chmod(0o600)
    return target


def export_with_key(
    src_path: Path, src_key: KeySource, target: Path, target_key: str | None
) -> Path:
    """Copy a database changing its encryption (plain ↔ encrypted) with sqlcipher_export."""
    if target.exists():
        raise FileExistsError(target)
    conn = connect(src_path, src_key, load_vec=True)
    try:
        new_key = _resolve(target_key) or ""
        conn.execute(f'ATTACH DATABASE ? AS target KEY "{new_key}"', (str(target),))
        conn.execute("SELECT sqlcipher_export('target')")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        conn.execute(f"PRAGMA target.user_version = {int(version)}")
        conn.execute("DETACH DATABASE target")
    finally:
        conn.close()
    target.chmod(0o600)
    return target
