"""Personal memory pages: notes, favourites, learning items, unresolved questions.

Personal data is the user's own: it can be managed in archived workspaces too ("read").
"""

from __future__ import annotations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from nexo.services import personal
from nexo.services.personal import PersonalError, TargetNotFoundError
from nexo.storage.workspace_models import LearningItem, Message, PersonalNote
from nexo.web.helpers import workspace_view

bp = Blueprint("personal", __name__, url_prefix="/w/<ws_uuid>")


def _back(default: str):  # type: ignore[no-untyped-def]
    # Forms send `next` with the current path. Only local paths are followed (no scheme,
    # no host, no protocol-relative URLs), so it cannot become an open redirect.
    target = request.form.get("next", "")
    if target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect(default)


def _guard(action):  # type: ignore[no-untyped-def]
    try:
        return action()
    except TargetNotFoundError:
        abort(404)
    except PersonalError as exc:
        abort(400, description=str(exc))


@bp.app_template_global("target_url")
def target_url(ws_uuid: str, kind: str, target_id: int | None) -> str | None:
    if target_id is None:
        return None
    if kind == "document":
        return url_for("documents.detail", ws_uuid=ws_uuid, document_id=target_id)
    if kind == "entity":
        return url_for("knowledge.entity", ws_uuid=ws_uuid, entity_id=target_id)
    if kind == "conversation":
        return url_for("assistant.show", ws_uuid=ws_uuid, conversation_id=target_id)
    return None


# --- Notes -------------------------------------------------------------------------------


@bp.get("/notas")
@workspace_view("read")
def notes(workspace, handle, db):  # type: ignore[no-untyped-def]
    return render_template("personal/notes.html", notes=personal.all_notes(db))


@bp.post("/notas")
@workspace_view("read")
def create_note(workspace, handle, db):  # type: ignore[no-untyped-def]
    _guard(
        lambda: personal.create_note(
            db,
            request.form.get("text", ""),
            request.form.get("target_kind", "none"),
            request.form.get("target_id", ""),
        )
    )
    flash("Nota guardada.", "success")
    return _back(url_for("personal.notes", ws_uuid=workspace.uuid))


def _note_or_404(db, note_id: int) -> PersonalNote:  # type: ignore[no-untyped-def]
    note = db.get(PersonalNote, note_id)
    if note is None:
        abort(404)
    return note


@bp.post("/notas/<int:note_id>/editar")
@workspace_view("read")
def edit_note(workspace, handle, db, note_id: int):  # type: ignore[no-untyped-def]
    note = _note_or_404(db, note_id)
    _guard(lambda: personal.update_note(db, note, request.form.get("text", "")))
    flash("Nota actualizada.", "success")
    return _back(url_for("personal.notes", ws_uuid=workspace.uuid))


@bp.post("/notas/<int:note_id>/eliminar")
@workspace_view("read")
def delete_note(workspace, handle, db, note_id: int):  # type: ignore[no-untyped-def]
    db.delete(_note_or_404(db, note_id))
    db.commit()
    flash("Nota eliminada.", "success")
    return _back(url_for("personal.notes", ws_uuid=workspace.uuid))


# --- Favourites ----------------------------------------------------------------------------


@bp.get("/favoritos")
@workspace_view("read")
def favorites(workspace, handle, db):  # type: ignore[no-untyped-def]
    return render_template("personal/favorites.html", favorites=personal.favorites(db))


@bp.post("/favoritos/alternar")
@workspace_view("read")
def toggle_favorite(workspace, handle, db):  # type: ignore[no-untyped-def]
    added = _guard(
        lambda: personal.toggle_favorite(
            db, request.form.get("kind", ""), request.form.get("target_id", "")
        )
    )
    flash("Añadido a favoritos." if added else "Quitado de favoritos.", "success")
    return _back(url_for("personal.favorites", ws_uuid=workspace.uuid))


# --- Learning ---------------------------------------------------------------------------------


@bp.get("/aprendizaje")
@workspace_view("read")
def learning(workspace, handle, db):  # type: ignore[no-untyped-def]
    return render_template("personal/learning.html", items=personal.learning_items(db))


@bp.post("/aprendizaje")
@workspace_view("read")
def create_learning(workspace, handle, db):  # type: ignore[no-untyped-def]
    _guard(
        lambda: personal.create_learning(
            db,
            request.form.get("title", ""),
            request.form.get("notes", ""),
            request.form.get("target_kind", "none"),
            request.form.get("target_id", ""),
        )
    )
    flash("Pendiente de aprendizaje registrado.", "success")
    return _back(url_for("personal.learning", ws_uuid=workspace.uuid))


def _item_or_404(db, item_id: int) -> LearningItem:  # type: ignore[no-untyped-def]
    item = db.get(LearningItem, item_id)
    if item is None:
        abort(404)
    return item


@bp.post("/aprendizaje/<int:item_id>/aprendido")
@workspace_view("read")
def learned(workspace, handle, db, item_id: int):  # type: ignore[no-untyped-def]
    item = _item_or_404(db, item_id)
    personal.set_learned(db, item, item.status != "learned")
    return redirect(url_for("personal.learning", ws_uuid=workspace.uuid))


@bp.post("/aprendizaje/<int:item_id>/eliminar")
@workspace_view("read")
def delete_learning(workspace, handle, db, item_id: int):  # type: ignore[no-untyped-def]
    db.delete(_item_or_404(db, item_id))
    db.commit()
    return redirect(url_for("personal.learning", ws_uuid=workspace.uuid))


# --- Unresolved questions ----------------------------------------------------------------


@bp.get("/preguntas")
@workspace_view("read")
def questions(workspace, handle, db):  # type: ignore[no-untyped-def]
    return render_template("personal/questions.html", questions=personal.unresolved_questions(db))


@bp.post("/preguntas/<int:message_id>/resolver")
@workspace_view("read")
def resolve_question(workspace, handle, db, message_id: int):  # type: ignore[no-untyped-def]
    message = db.get(Message, message_id)
    if message is None or message.role != "assistant":
        abort(404)
    personal.resolve_question(db, message)
    flash("Pregunta marcada como resuelta.", "success")
    return _back(url_for("personal.questions", ws_uuid=workspace.uuid))
