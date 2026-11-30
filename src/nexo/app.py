"""Application factory and data-directory context."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from flask import Flask
from flask_wtf import CSRFProtect

from nexo import __version__  # noqa: F401 - re-exported for templates and tests
from nexo.config import ConfigError, Settings, ensure_data_dirs, load_settings
from nexo.storage.stores import GlobalStore, WorkspaceStore

_WEB = Path(__file__).resolve().parent / "web"
csrf = CSRFProtect()


@dataclass
class NexoContext:
    settings: Settings
    global_store: GlobalStore
    workspace_store: WorkspaceStore
    # AI providers (None when no model is configured). Typed loosely so tests can plug
    # in fakes implementing nexo.ai.provider.EmbeddingProvider / LLMProvider.
    embedder: Any = None
    llm: Any = None
    _client: Any = None

    def close(self) -> None:
        self.workspace_store.dispose_all()
        self.global_store.dispose()
        if self._client is not None:
            self._client.close()


def open_stores(settings: Settings, migrate_global: bool = True) -> NexoContext:
    """Open the data directory. A brand-new global database is created on first run;
    an existing outdated one requires `nexo db upgrade` (no implicit migrations)."""
    ensure_data_dirs(settings)
    global_store = GlobalStore(settings)
    if not global_store.readable:
        pass  # encrypted and locked: checked at unlock time (`check_global`)
    elif global_store.revision() is None:
        if not migrate_global:
            raise ConfigError("No existe la base global. Ejecuta `nexo db upgrade`.")
        global_store.upgrade()
    else:
        check_global(global_store)
    ctx = NexoContext(settings, global_store, WorkspaceStore(settings))
    if settings.llm_embedding_model or settings.llm_chat_model:
        from nexo.ai.openai_compat import OpenAICompatProvider

        client = OpenAICompatProvider(settings)
        ctx._client = client
        ctx.embedder = client if settings.llm_embedding_model else None
        ctx.llm = client if settings.llm_chat_model else None
    return ctx


def check_global(global_store: GlobalStore) -> None:
    if not global_store.is_current():
        raise ConfigError("La base global necesita migrarse: ejecuta `nexo db upgrade`.")


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or load_settings()
    ctx = open_stores(settings)

    app = Flask(
        "nexo",
        template_folder=str(_WEB / "templates"),
        static_folder=str(_WEB / "static"),
    )
    app.config.update(
        SECRET_KEY=settings.secret_key,
        MAX_CONTENT_LENGTH=settings.max_upload_bytes + 256 * 1024,
        SESSION_COOKIE_NAME="nexo_session",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        WTF_CSRF_TIME_LIMIT=None,  # bound to the session lifetime instead
        WTF_CSRF_SSL_STRICT=False,  # plain HTTP on loopback
        SEND_FILE_MAX_AGE_DEFAULT=3600,
        TEMPLATES_AUTO_RELOAD=False,
    )
    app.extensions["nexo"] = ctx

    from nexo.web import register

    register(app)
    csrf.init_app(app)

    if not settings.testing:
        logging.basicConfig(
            level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
        )
    return app
