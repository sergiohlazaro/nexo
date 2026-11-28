from __future__ import annotations

from flask import Blueprint, abort, render_template, request

from nexo.services import diagrams
from nexo.storage.workspace_models import Entity
from nexo.web.helpers import workspace_view

bp = Blueprint("diagrams", __name__, url_prefix="/w/<ws_uuid>/diagramas")


@bp.get("/responsabilidades")
@workspace_view("read")
def responsibilities(workspace, handle, db):  # type: ignore[no-untyped-def]
    include = request.args.get("pendientes") == "1"
    return render_template(
        "diagrams/responsibilities.html",
        diagram=diagrams.responsibilities(db, include),
        include_pending=include,
    )


@bp.get("/guia/<int:entity_id>")
@workspace_view("read")
def procedure(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    item = db.get(Entity, entity_id)
    if item is None or item.type != "procedimiento":
        abort(404)
    boxes, width, height = diagrams.procedure(db, item)
    return render_template(
        "diagrams/procedure.html", procedure=item, boxes=boxes, width=width, height=height
    )
