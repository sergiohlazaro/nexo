from __future__ import annotations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from nexo.ai.provider import AIUnavailableError
from nexo.services import documents, guides
from nexo.services.guides import GuideError
from nexo.storage.workspace_models import Entity, ProcedureStep
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("guides", __name__, url_prefix="/w/<ws_uuid>/guias")


def _procedure_or_404(db, entity_id: int) -> Entity:  # type: ignore[no-untyped-def]
    entity = db.get(Entity, entity_id)
    if entity is None or entity.type != "procedimiento":
        abort(404)
    return entity


def _step_or_404(db, step_id: int) -> ProcedureStep:  # type: ignore[no-untyped-def]
    step = db.get(ProcedureStep, step_id)
    if step is None:
        abort(404)
    return step


def _to_guide(workspace, entity_id: int):  # type: ignore[no-untyped-def]
    return redirect(url_for("guides.show", ws_uuid=workspace.uuid, entity_id=entity_id))


@bp.get("/<int:entity_id>")
@workspace_view("read")
def show(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    procedure = _procedure_or_404(db, entity_id)
    return render_template(
        "guides/show.html",
        procedure=procedure,
        steps=guides.steps_for(db, procedure),
        context=guides.guide_context(db, procedure),
        ai_configured=nexo().llm is not None,
    )


@bp.post("/<int:entity_id>/proponer")
@workspace_view("write")
def propose(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    procedure = _procedure_or_404(db, entity_id)
    raw = request.form.get("document_id", "")
    document = documents.get_live(db, int(raw)) if raw.isdigit() else None
    if document is None:
        abort(404)
    llm = nexo().llm
    if llm is None:
        flash("IA no disponible: no hay modelo de chat configurado.", "error")
        return _to_guide(workspace, entity_id)
    try:
        result = guides.propose_steps(db, procedure, document, llm)
    except AIUnavailableError as exc:
        flash(str(exc), "error")
    except GuideError as exc:
        flash(str(exc), "error")
    else:
        detail = f"{result.accepted} pasos propuestos (pendientes de revisión)"
        if result.discarded:
            detail += f", {result.discarded} descartados por no tener cita en el documento"
        if result.duplicated:
            detail += f", {result.duplicated} ya existían"
        flash(detail + ".", "info")
    return _to_guide(workspace, entity_id)


@bp.post("/<int:entity_id>/paso")
@workspace_view("read")
def add_own(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    procedure = _procedure_or_404(db, entity_id)
    try:
        guides.add_own_step(db, procedure, request.form.get("text", ""))
    except GuideError as exc:
        flash(str(exc), "error")
    return _to_guide(workspace, entity_id)


def _review(db, step_id: int, status: str, workspace):  # type: ignore[no-untyped-def]
    step = _step_or_404(db, step_id)
    try:
        guides.set_step_review(db, step, status)
    except GuideError:
        abort(400)
    return _to_guide(workspace, step.procedure_id)


@bp.post("/paso/<int:step_id>/verificar")
@workspace_view("write")
def verify(workspace, handle, db, step_id: int):  # type: ignore[no-untyped-def]
    return _review(db, step_id, "verified", workspace)


@bp.post("/paso/<int:step_id>/rechazar")
@workspace_view("write")
def reject(workspace, handle, db, step_id: int):  # type: ignore[no-untyped-def]
    return _review(db, step_id, "rejected", workspace)


@bp.post("/paso/<int:step_id>/subir")
@workspace_view("read")
def move_up(workspace, handle, db, step_id: int):  # type: ignore[no-untyped-def]
    step = _step_or_404(db, step_id)
    guides.move_step(db, step, -1)
    return _to_guide(workspace, step.procedure_id)


@bp.post("/paso/<int:step_id>/bajar")
@workspace_view("read")
def move_down(workspace, handle, db, step_id: int):  # type: ignore[no-untyped-def]
    step = _step_or_404(db, step_id)
    guides.move_step(db, step, 1)
    return _to_guide(workspace, step.procedure_id)


@bp.post("/paso/<int:step_id>/eliminar")
@workspace_view("read")
def delete(workspace, handle, db, step_id: int):  # type: ignore[no-untyped-def]
    step = _step_or_404(db, step_id)
    procedure_id = step.procedure_id
    try:
        guides.delete_own_step(db, step)
    except GuideError:
        abort(400)
    return _to_guide(workspace, procedure_id)
