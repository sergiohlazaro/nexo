"""Programmatic Alembic runner for the two migration environments (ADR 0002)."""

from __future__ import annotations

import sqlite3
from functools import cache
from pathlib import Path
from typing import Literal

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

Kind = Literal["global", "workspace"]
_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def _config(kind: Kind) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(_MIGRATIONS_DIR / kind))
    return cfg


@cache
def head_revision(kind: Kind) -> str:
    head = ScriptDirectory.from_config(_config(kind)).get_current_head()
    if head is None:  # pragma: no cover - there is always at least one revision
        raise RuntimeError(f"No hay migraciones para {kind}")
    return head


def current_revision(db_path: Path) -> str | None:
    """Read the applied revision without going through SQLAlchemy (cheap, read-only)."""
    if not db_path.exists():
        return None
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.OperationalError:
        return None
    finally:
        conn.close()
    return row[0] if row else None


def upgrade(engine: Engine, kind: Kind, revision: str = "head") -> None:
    cfg = _config(kind)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, revision)


def downgrade(engine: Engine, kind: Kind, revision: str) -> None:
    cfg = _config(kind)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, revision)


def backup(db_path: Path, suffix: str) -> Path:
    """Copy a database with SQLite's online backup API (consistent even with WAL)."""
    target = db_path.with_name(f"{db_path.name}.pre-{suffix}")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    target.chmod(0o600)
    return target


@cache
def known_revisions(kind: Kind) -> frozenset[str]:
    return frozenset(
        rev.revision for rev in ScriptDirectory.from_config(_config(kind)).walk_revisions()
    )
