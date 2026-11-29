from __future__ import annotations

from flask import Blueprint, g, render_template

from nexo import __version__
from nexo.ai.health import check_ai
from nexo.jobs.worker import worker_alive
from nexo.search import semantic
from nexo.services import workspaces
from nexo.storage.stores import WorkspaceNeedsMigrationError, WorkspaceNotFoundError
from nexo.web.helpers import nexo

bp = Blueprint("system", __name__)


@bp.get("/estado/ia")
def ai_status():  # type: ignore[no-untyped-def]
    return render_template("system/_ai_status.html", status=check_ai(nexo().settings.llm_base_url))


@bp.get("/configuracion")
def settings_page():  # type: ignore[no-untyped-def]
    settings = nexo().settings
    ai = check_ai(settings.llm_base_url)
    return render_template(
        "system/settings.html",
        settings=settings,
        ai=ai,
        indexes=_indexes(settings),
        missing_models=[
            m
            for m in (settings.llm_chat_model, settings.llm_embedding_model)
            if m and ai.available and m not in ai.models
        ],
        worker_ok=worker_alive(settings),
        version=__version__,
    )


def _indexes(settings):  # type: ignore[no-untyped-def]
    """Embedding model of each visible workspace's semantic index (criterion 7.7)."""
    rows = []
    for ws in workspaces.list_for_user(g.gdb, g.user.id):
        try:
            handle = nexo().workspace_store.open(ws.uuid)
        except (WorkspaceNotFoundError, WorkspaceNeedsMigrationError):
            continue
        with handle.session() as s:
            info = semantic.index_info(s)
            vectors = semantic.vector_count(s)
        rows.append(
            {
                "workspace": ws,
                "model": info.model if info else "",
                "dim": info.dim if info else None,
                "vectors": vectors,
                "mismatch": bool(info and info.model != settings.llm_embedding_model),
            }
        )
    return rows
