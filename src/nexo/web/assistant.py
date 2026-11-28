from __future__ import annotations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from nexo.services import conversations, personal
from nexo.services.conversations import QuestionError
from nexo.storage.workspace_models import Conversation
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("assistant", __name__, url_prefix="/w/<ws_uuid>/asistente")


def _render(db, conversation):  # type: ignore[no-untyped-def]
    messages = conversation.messages if conversation else []
    payloads = {m.id: conversations.payload(m) for m in messages if m.role == "assistant"}
    cited = {
        s["chunk_id"]
        for p in payloads.values()
        for s in p.get("sources", [])
        if isinstance(s, dict) and isinstance(s.get("chunk_id"), int)
    }
    ctx = nexo()
    return render_template(
        "assistant/index.html",
        conversations=conversations.list_conversations(db),
        conversation=conversation,
        messages=messages,
        payloads=payloads,
        live_chunks=conversations.live_chunk_ids(db, cited),
        superseded_versions=conversations.superseded_version_ids(
            db,
            {
                s["version_id"]
                for p in payloads.values()
                for s in p.get("sources", [])
                if isinstance(s, dict) and isinstance(s.get("version_id"), int)
            },
        ),
        ai_configured=ctx.llm is not None,
        chat_model=ctx.llm.chat_model if ctx.llm is not None else "",
        is_favorite=bool(conversation)
        and personal.is_favorite(db, "conversation", conversation.id),
    )


@bp.get("")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    return _render(db, None)


@bp.get("/<int:conversation_id>")
@workspace_view("read")
def show(workspace, handle, db, conversation_id: int):  # type: ignore[no-untyped-def]
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        abort(404)
    return _render(db, conversation)


@bp.post("/preguntar")
@workspace_view("read")
def ask(workspace, handle, db):  # type: ignore[no-untyped-def]
    conversation = None
    raw_id = request.form.get("conversation_id", "")
    if raw_id:
        if not raw_id.isdigit():
            abort(404)
        conversation = db.get(Conversation, int(raw_id))
        if conversation is None:
            abort(404)
    ctx = nexo()
    try:
        conversation, reply = conversations.ask(
            db, conversation, request.form.get("question", ""), ctx.embedder, ctx.llm
        )
    except QuestionError as exc:
        flash(str(exc), "error")
        if conversation is not None:
            return redirect(
                url_for("assistant.show", ws_uuid=workspace.uuid, conversation_id=conversation.id)
            )
        return redirect(url_for("assistant.index", ws_uuid=workspace.uuid))
    target = url_for("assistant.show", ws_uuid=workspace.uuid, conversation_id=conversation.id)
    return redirect(f"{target}#m{reply.id}")


@bp.post("/<int:conversation_id>/eliminar")
@workspace_view("read")
def delete(workspace, handle, db, conversation_id: int):  # type: ignore[no-untyped-def]
    conversation = db.get(Conversation, conversation_id)
    if conversation is None:
        abort(404)
    conversations.delete(db, conversation)
    flash("Conversación eliminada.", "success")
    return redirect(url_for("assistant.index", ws_uuid=workspace.uuid))
