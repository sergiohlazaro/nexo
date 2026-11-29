"""NEXO: local professional knowledge assistant.

The package root is kept import-light: the isolated document parser
(`nexo.ingestion.sandbox_child`) starts a fresh interpreter per document and must not
load Flask, SQLAlchemy or Alembic. The application objects live in `nexo.app` and are
re-exported lazily.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

__version__ = "0.1.0"
_LAZY = {"create_app", "open_stores", "NexoContext", "csrf"}

if TYPE_CHECKING:
    from nexo.app import NexoContext, create_app, csrf, open_stores  # noqa: F401


def __getattr__(name: str) -> Any:
    if name in _LAZY:
        from nexo import app

        return getattr(app, name)
    raise AttributeError(f"module 'nexo' has no attribute {name!r}")
