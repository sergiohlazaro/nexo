"""Programmatic Alembic runner for the two migration environments (ADR 0002)."""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Literal

import sqlcipher3
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from nexo.storage.db import KeySource, connect, snapshot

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


def current_revision(db_path: Path, key: KeySource = None) -> str | None:
    """Read the applied revision without going through SQLAlchemy (cheap)."""
    if not db_path.exists():
        return None
    conn = connect(db_path, key)
    try:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlcipher3.DatabaseError:  # no table yet, or wrong key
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


def backup(db_path: Path, suffix: str, key: KeySource = None) -> Path:
    """Copy a database with the online backup API (consistent even with WAL); an
    encrypted database stays encrypted."""
    target = db_path.with_name(f"{db_path.name}.pre-{suffix}")
    target.unlink(missing_ok=True)
    return snapshot(db_path, target, key)


@cache
def known_revisions(kind: Kind) -> frozenset[str]:
    return frozenset(
        rev.revision for rev in ScriptDirectory.from_config(_config(kind)).walk_revisions()
    )
