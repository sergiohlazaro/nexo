from __future__ import annotations

from flask import Blueprint, Response, abort, redirect, render_template, request, url_for
from sqlalchemy import select

from nexo.services import documents
from nexo.skills import ai_skills, base, export, raci
from nexo.skills.base import CATALOGUE, SkillInputError
from nexo.storage.workspace_models import Conversation, DocumentVersion, Entity, SkillRun
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("skills", __name__, url_prefix="/w/<ws_uuid>")


def _llm_or_unavailable():  # type: ignore[no-untyped-def]
    llm = nexo().llm
    if llm is None:
        from nexo.ai.provider import AIUnavailableError

        raise AIUnavailableError("IA no disponible: no hay modelo de chat configurado.")
    return llm


def _document(db):  # type: ignore[no-untyped-def]
    raw = request.form.get("document_id", "")
    doc = documents.get_live(db, int(raw)) if raw.isdigit() else None
    if doc is None or doc.effective_version is None or not doc.effective_version.chunk_count:
        raise SkillInputError("documento")
    return doc


def _version(db, raw: str):  # type: ignore[no-untyped-def]
    version = db.get(DocumentVersion, int(raw)) if raw.isdigit() else None
    if version is None or version.document.deleted_at is not None:
        raise SkillInputError("versión")
    return version


def _to_run(workspace, record):  # type: ignore[no-untyped-def]
    return redirect(url_for("skills.show_run", ws_uuid=workspace.uuid, run_id=record.id))


@bp.get("/habilidades")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    recent = db.scalars(select(SkillRun).order_by(SkillRun.id.desc()).limit(20)).all()
    return render_template(
        "skills/index.html",
        catalogue=CATALOGUE,
        recent=recent,
        docs=documents.list_documents(db),
        ai_configured=nexo().llm is not None,
    )


@bp.get("/habilidades/raci")
@workspace_view("read")
def raci_view(workspace, handle, db):  # type: ignore[no-untyped-def]
    include = request.args.get("pendientes") == "1"
    matrix = {}

    def action():  # type: ignore[no-untyped-def]
        matrix.update(raci.build(db, include))
        return {"rows": len(matrix["rows"]), "columns": len(matrix["columns"])}, ""

    base.run(db, "raci", "espacio", {"pendientes": include}, action)
    return render_template("skills/raci.html", matrix=matrix)


@bp.get("/habilidades/raci.csv")
@workspace_view("read")
def raci_csv(workspace, handle, db):  # type: ignore[no-untyped-def]
    include = request.args.get("pendientes") == "1"
    content = {}

    def action():  # type: ignore[no-untyped-def]
        content["csv"] = raci.to_csv(raci.build(db, include))
        return {"format": "csv"}, ""

    base.run(db, "raci", "espacio (CSV)", {"pendientes": include}, action)
    return Response(
        "﻿" + content.get("csv", ""),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="matriz-raci.csv"'},
    )


def _run_ai(workspace, db, key: str, target: str, params, compute, background=False):  # type: ignore[no-untyped-def]
    if background and nexo().llm is not None:
        return _to_run(workspace, base.start_background(db, key, target, params))
    try:
        record = base.run(
            db, key, target, params, lambda: (compute(_llm_or_unavailable()), nexo().llm.chat_model)
        )
    except SkillInputError:
        abort(404)
    return _to_run(workspace, record)


@bp.post("/habilidades/resumen")
@workspace_view("read")
def summary(workspace, handle, db):  # type: ignore[no-untyped-def]
    try:
        doc = _document(db)
    except SkillInputError:
        abort(404)
    return _run_ai(
        workspace,
        db,
        "summary",
        doc.title,
        {"document_id": doc.id},
        lambda llm: ai_skills.summarize(db, doc, llm),
        background=ai_skills.needs_background(db, doc),
    )


@bp.post("/habilidades/glosario")
@workspace_view("read")
def glossary(workspace, handle, db):  # type: ignore[no-untyped-def]
    try:
        doc = _document(db)
    except SkillInputError:
        abort(404)
    return _run_ai(
        workspace,
        db,
        "glossary",
        doc.title,
        {"document_id": doc.id},
        lambda llm: ai_skills.glossary(db, doc, llm),
        background=ai_skills.needs_background(db, doc),
    )


@bp.post("/habilidades/cambios")
@workspace_view("read")
def changes(workspace, handle, db):  # type: ignore[no-untyped-def]
    try:
        a = _version(db, request.form.get("a", ""))
        b = _version(db, request.form.get("b", ""))
    except SkillInputError:
        abort(404)
    target = f"{a.document.title} → {b.document.title}"
    return _run_ai(
        workspace,
        db,
        "changes",
        target,
        {"a": a.id, "b": b.id},
        lambda llm: ai_skills.version_changes(db, a, b, llm),
    )


@bp.get("/habilidades/ejecucion/<int:run_id>")
@workspace_view("read")
def show_run(workspace, handle, db, run_id: int):  # type: ignore[no-untyped-def]
    record = db.get(SkillRun, run_id)
    if record is None:
        abort(404)
    return render_template(
        "skills/run.html",
        record=record,
        skill=CATALOGUE.get(record.skill),
        out=base.output_of(record),
    )


@bp.get("/exportar/<kind>/<int:target_id>")
@workspace_view("read")
def export_markdown(workspace, handle, db, kind: str, target_id: int):  # type: ignore[no-untyped-def]
    builders = {
        "guia": (Entity, export.guide, lambda e: e.type == "procedimiento"),
        "entidad": (Entity, export.entity, lambda e: True),
        "conversacion": (Conversation, export.conversation, lambda c: True),
    }
    if kind not in builders:
        abort(404)
    model, build, allowed = builders[kind]
    item = db.get(model, target_id)
    if item is None or not allowed(item):
        abort(404)
    result = {}

    def action():  # type: ignore[no-untyped-def]
        result["file"] = build(db, item)
        return {"kind": kind, "filename": result["file"][0]}, ""

    record = base.run(db, "export", f"{kind} {target_id}", {"kind": kind}, action)
    if record.status != "ok":
        abort(500)
    filename, content = result["file"]
    return Response(
        content,
        mimetype="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
