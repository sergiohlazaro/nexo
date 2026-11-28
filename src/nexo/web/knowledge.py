from __future__ import annotations

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from nexo.knowledge import service
from nexo.knowledge.service import KnowledgeError
from nexo.knowledge.vocabulary import (
    ENTITY_TYPES,
    ENTITY_TYPES_PLURAL,
    ORGANIZATIONAL,
    ORIGINS,
    PREDICATES,
    REVIEW_STATUSES,
    VALUE,
)
from nexo.services import audit, documents, guides, personal
from nexo.storage.workspace_models import Assertion, Conflict, Entity
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("knowledge", __name__, url_prefix="/w/<ws_uuid>/conocimiento")

SECTIONS = {
    "explorer": ("Explorador de conocimiento", None),
    "people": ("Personas y equipos", ORGANIZATIONAL),
    "processes": ("Procesos", ("proceso",)),
    "procedures": ("Procedimientos", ("procedimiento",)),
}


@bp.app_context_processor
def vocabulary():  # type: ignore[no-untyped-def]
    return {
        "ENTITY_TYPES": ENTITY_TYPES,
        "ENTITY_TYPES_PLURAL": ENTITY_TYPES_PLURAL,
        "PREDICATES": PREDICATES,
        "ORIGINS": ORIGINS,
        "REVIEW_STATUSES": REVIEW_STATUSES,
        "VALUE": VALUE,
    }


def _entity_or_404(db, entity_id: int) -> Entity:  # type: ignore[no-untyped-def]
    entity = db.get(Entity, entity_id)
    if entity is None:
        abort(404)
    return entity


def _list(section: str, db):  # type: ignore[no-untyped-def]
    title, types = SECTIONS[section]
    requested = request.args.get("tipo", "")
    if section == "explorer" and requested in ENTITY_TYPES:
        types = (requested,)
    query = request.args.get("q", "").strip()[:100]
    counts = service.type_counts(db)
    return render_template(
        "knowledge/explorer.html",
        section=section,
        title=title,
        rows=service.list_entities(db, types, query),
        counts=counts,
        selected_type=requested if section == "explorer" else "",
        query=query,
        default_type=(types[0] if types else "persona"),
        ai_configured=nexo().llm is not None,
    )


@bp.get("/explorador")
@workspace_view("read")
def explorer(workspace, handle, db):  # type: ignore[no-untyped-def]
    return _list("explorer", db)


@bp.get("/personas")
@workspace_view("read")
def people(workspace, handle, db):  # type: ignore[no-untyped-def]
    return _list("people", db)


@bp.get("/procesos")
@workspace_view("read")
def processes(workspace, handle, db):  # type: ignore[no-untyped-def]
    return _list("processes", db)


@bp.get("/procedimientos")
@workspace_view("read")
def procedures(workspace, handle, db):  # type: ignore[no-untyped-def]
    return _list("procedures", db)


def _render_entity(db, entity: Entity, error: str | None = None, status: int = 200):  # type: ignore[no-untyped-def]
    outgoing, incoming = service.entity_relations(db, entity)
    allowed = [p for p in PREDICATES.values() if entity.type in p.subjects]
    return render_template(
        "knowledge/entity.html",
        entity=entity,
        outgoing=outgoing,
        incoming=incoming,
        allowed_predicates=allowed,
        error=error,
        notes=personal.notes_for(db, "entity", entity.id),
        is_favorite=personal.is_favorite(db, "entity", entity.id),
        steps=guides.steps_for(db, entity) if entity.type == "procedimiento" else None,
    ), status


@bp.get("/entidad/<int:entity_id>")
@workspace_view("read")
def entity(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    return _render_entity(db, _entity_or_404(db, entity_id))


@bp.post("/entidad/nueva")
@workspace_view("write")
def create_entity(workspace, handle, db):  # type: ignore[no-untyped-def]
    try:
        entity = service.create_entity(
            db, request.form.get("type", ""), request.form.get("name", "")[:200]
        )
        db.commit()
    except KnowledgeError as exc:
        db.rollback()
        flash(str(exc), "error")
        return redirect(request.referrer or url_for("knowledge.explorer", ws_uuid=workspace.uuid))
    return redirect(url_for("knowledge.entity", ws_uuid=workspace.uuid, entity_id=entity.id))


@bp.post("/entidad/<int:entity_id>/relacion")
@workspace_view("write")
def add_relation(workspace, handle, db, entity_id: int):  # type: ignore[no-untyped-def]
    entity = _entity_or_404(db, entity_id)
    try:
        service.add_manual_assertion(
            db,
            entity,
            request.form.get("predicate", ""),
            request.form.get("target", "")[:300],
            request.form.get("target_type", ""),
        )
        db.commit()
    except KnowledgeError as exc:
        db.rollback()
        return _render_entity(db, entity, str(exc), 400)
    flash("Relación añadida.", "success")
    return redirect(url_for("knowledge.entity", ws_uuid=workspace.uuid, entity_id=entity.id))


def _review(db, assertion_id: int, status: str, workspace):  # type: ignore[no-untyped-def]
    assertion = db.get(Assertion, assertion_id)
    if assertion is None:
        abort(404)
    service.set_review(db, assertion, status)
    db.commit()
    audit.record(
        g.gdb,
        f"knowledge_{status}",
        user_id=g.user.id,
        workspace_id=workspace.id,
        assertion_id=assertion_id,
    )
    g.gdb.commit()
    return redirect(request.referrer or url_for("knowledge.review", ws_uuid=workspace.uuid))


@bp.post("/afirmacion/<int:assertion_id>/verificar")
@workspace_view("write")
def verify(workspace, handle, db, assertion_id: int):  # type: ignore[no-untyped-def]
    return _review(db, assertion_id, "verified", workspace)


@bp.post("/afirmacion/<int:assertion_id>/rechazar")
@workspace_view("write")
def reject(workspace, handle, db, assertion_id: int):  # type: ignore[no-untyped-def]
    return _review(db, assertion_id, "rejected", workspace)


@bp.post("/conflicto/<int:conflict_id>/resolver")
@workspace_view("write")
def resolve(workspace, handle, db, conflict_id: int):  # type: ignore[no-untyped-def]
    conflict = db.get(Conflict, conflict_id)
    if conflict is None or conflict.status != "open":
        abort(404)
    try:
        service.resolve_conflict(db, conflict, request.form.get("decision", ""))
    except KnowledgeError:
        abort(400)
    db.commit()
    flash("Contradicción resuelta.", "success")
    return redirect(url_for("knowledge.review", ws_uuid=workspace.uuid))


@bp.get("/pendientes")
@workspace_view("read")
def review(workspace, handle, db):  # type: ignore[no-untyped-def]
    view = request.args.get("vista", "propuestas")
    if view not in ("propuestas", "obsoletas", "lagunas"):
        view = "propuestas"
    conflicts = service.open_conflicts(db)
    pending = service.assertions_by_status(db, "pending")
    obsolete = service.assertions_by_status(db, "obsolete")
    gaps = service.gaps(db)
    return render_template(
        "knowledge/review.html",
        open_questions=personal.unresolved_questions(db),
        view=view,
        conflicts=conflicts,
        pending=pending,
        obsolete=obsolete,
        gaps=gaps,
    )


@bp.post("/extraer")
@workspace_view("write")
def extract_all(workspace, handle, db):  # type: ignore[no-untyped-def]
    if nexo().llm is None:
        flash("No hay modelo de chat configurado para extraer conocimiento.", "error")
    else:
        count = documents.request_extraction(db, documents.extractable_versions(db))
        flash(f"Extracción de conocimiento en cola para {count} documentos.", "info")
    return redirect(url_for("knowledge.review", ws_uuid=workspace.uuid))
