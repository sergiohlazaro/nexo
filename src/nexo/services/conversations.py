"""Assistant conversations of one workspace.

Each question is answered on its own (previous turns are not sent to the model): it
keeps answers grounded only in retrieved documents and limits memory contamination.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.ai.provider import EmbeddingProvider, LLMProvider
from nexo.rag import orchestrator
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import (
    Chunk,
    Citation,
    Conversation,
    Document,
    DocumentVersion,
    Message,
)

MAX_QUESTION = 2000


class QuestionError(ValueError):
    pass


def list_conversations(session: Session) -> list[Conversation]:
    return list(
        session.scalars(select(Conversation).order_by(Conversation.updated_at.desc()).limit(100))
    )


def ask(
    session: Session,
    conversation: Conversation | None,
    question: str,
    embedder: EmbeddingProvider | None,
    llm: LLMProvider | None,
) -> tuple[Conversation, Message]:
    question = " ".join((question or "").split())
    if not question:
        raise QuestionError("Escribe una pregunta.")
    if len(question) > MAX_QUESTION:
        raise QuestionError(f"La pregunta no puede superar {MAX_QUESTION} caracteres.")
    if conversation is None:
        conversation = Conversation(title=question[:200])
        session.add(conversation)
    conversation.updated_at = utcnow()
    session.add(Message(conversation=conversation, role="user", content=question))
    session.flush()

    result = orchestrator.answer(session, question, embedder, llm)
    content = (
        "\n".join(s["text"] for s in result.statements) if result.statements else result.message
    )
    reply = Message(
        conversation=conversation,
        role="assistant",
        content=content,
        status=result.status,
        payload_json=json.dumps(result.to_payload(), ensure_ascii=False),
        model=result.model,
    )
    session.add(reply)
    session.flush()
    for source in result.sources:
        session.add(
            Citation(
                message_id=reply.id,
                alias=source.alias,
                chunk_id=source.chunk_id,
                document_id=source.document_id,
                version_id=source.version_id,
            )
        )
    session.commit()
    return conversation, reply


def payload(message: Message) -> dict[str, Any]:
    try:
        data = json.loads(message.payload_json or "{}")
    except json.JSONDecodeError:
        data = {}
    return data if isinstance(data, dict) else {}


def live_chunk_ids(session: Session, chunk_ids: set[int]) -> set[int]:
    """Cited chunks that still exist in a non-deleted document."""
    if not chunk_ids:
        return set()
    return set(
        session.scalars(
            select(Chunk.id)
            .join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(Chunk.id.in_(chunk_ids), Document.deleted_at.is_(None))
        )
    )


def delete(session: Session, conversation: Conversation) -> None:
    session.delete(conversation)
    session.commit()
