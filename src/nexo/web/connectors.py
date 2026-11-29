from __future__ import annotations

import json

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy import select

from nexo.connectors.base import ConnectorError
from nexo.connectors.sync import SYNC_SOURCE, add_source
from nexo.jobs import queue
from nexo.services import audit
from nexo.storage.workspace_models import ConnectorItem, ConnectorSource
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("connectors", __name__, url_prefix="/w/<ws_uuid>/carpetas")


def _sources(db):  # type: ignore[no-untyped-def]
    rows = []
    for source in db.scalars(select(ConnectorSource).order_by(ConnectorSource.id)):
        count = len(
            db.scalars(select(ConnectorItem.id).where(ConnectorItem.source_id == source.id)).all()
        )
        rows.append(
            {
                "source": source,
                "report": json.loads(source.last_report_json or "{}"),
                "files": count,
                "running": queue.pending_for(db, SYNC_SOURCE, source.id) is not None,
            }
        )
    return rows


@bp.route("", methods=["GET", "POST"])
@workspace_view("read")
def index(workspace, _handle, db):  # type: ignore[no-untyped-def]
    error, path = None, ""
    if request.method == "POST":
        if workspace.status != "active":
            error = "El espacio está archivado: no se pueden añadir carpetas."
        else:
            path = request.form.get("path", "")
            try:
                source = add_source(db, nexo().settings, "folder", path)
                queue.enqueue(db, SYNC_SOURCE, source.id, max_attempts=1)
                db.commit()
            except ConnectorError as exc:
                db.rollback()
                error = str(exc)
            else:
                audit.record(g.gdb, "connector_add", user_id=g.user.id, workspace_id=workspace.id)
                g.gdb.commit()
                flash("Carpeta añadida. La primera sincronización está en cola.", "success")
                return redirect(url_for("connectors.index", ws_uuid=workspace.uuid))
    return render_template("connectors/index.html", sources=_sources(db), error=error, path=path), (
        400 if error else 200
    )


@bp.post("/<int:source_id>/sincronizar")
@workspace_view("write")
def sync(workspace, _handle, db, source_id: int):  # type: ignore[no-untyped-def]
    source = db.get(ConnectorSource, source_id)
    if source is not None and queue.pending_for(db, SYNC_SOURCE, source.id) is None:
        queue.enqueue(db, SYNC_SOURCE, source.id, max_attempts=1)
        db.commit()
        flash("Sincronización en cola.", "info")
    return redirect(url_for("connectors.index", ws_uuid=workspace.uuid))


@bp.post("/<int:source_id>/quitar")
@workspace_view("write")
def remove(workspace, _handle, db, source_id: int):  # type: ignore[no-untyped-def]
    source = db.get(ConnectorSource, source_id)
    if source is not None:
        db.delete(source)
        db.commit()
        flash("Carpeta quitada. Sus documentos siguen en el espacio.", "info")
    return redirect(url_for("connectors.index", ws_uuid=workspace.uuid))
