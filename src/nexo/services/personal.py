"""Personal memory of the user in one workspace (Phase 5).

Notes, own steps and learning items are the user's: they are never turned into corporate
knowledge and never used as sources by the assistant (REQUISITOS §F).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nexo.knowledge.text import normalize
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import (
    Conversation,
    Document,
    Entity,
    Favorite,
    LearningItem,
    Message,
    PersonalNote,
)

NOTE_TARGETS = ("document", "entity", "none")
FAVORITE_TARGETS = ("document", "entity", "conversation")
MAX_TEXT = 5000


class PersonalError(ValueError):
    """Invalid input (400). The message is shown to the user."""


class TargetNotFoundError(LookupError):
    """The referenced document, entity or conversation is not in this workspace (404)."""


@dataclass(frozen=True)
class Target:
    kind: str
    id: int | None
    label: str


def target(session: Session, kind: str, raw_id: object, allowed: tuple[str, ...]) -> Target:
    if kind not in allowed:
        raise PersonalError("Destino no válido.")
    if kind == "none":
        return Target("none", None, "")
    try:
        target_id = int(str(raw_id))
    except ValueError as exc:
        raise TargetNotFoundError(kind) from exc
    label = target_label(session, kind, target_id)
    if label is None:
        raise TargetNotFoundError(kind)
    return Target(kind, target_id, label)


def target_label(session: Session, kind: str, target_id: int | None) -> str | None:
    if target_id is None:
        return None
    if kind == "document":
        doc = session.get(Document, target_id)
        return doc.title if doc is not None and doc.deleted_at is None else None
    if kind == "entity":
        entity = session.get(Entity, target_id)
        return entity.name if entity is not None else None
    if kind == "conversation":
        conv = session.get(Conversation, target_id)
        return conv.title if conv is not None else None
    return None


def _text(value: str, field: str = "texto") -> str:
    value = (value or "").strip()
    if not value:
        raise PersonalError(f"El {field} no puede estar vacío.")
    return value[:MAX_TEXT]


# --- Notes -----------------------------------------------------------------------------------


def create_note(session: Session, text: str, kind: str, raw_id: object) -> PersonalNote:
    tgt = target(session, kind, raw_id, NOTE_TARGETS)
    note = PersonalNote(text=_text(text), target_kind=tgt.kind, target_id=tgt.id)
    session.add(note)
    session.commit()
    return note


def update_note(session: Session, note: PersonalNote, text: str) -> None:
    note.text = _text(text)
    session.commit()


def notes_for(session: Session, kind: str, target_id: int | None) -> list[PersonalNote]:
    return list(
        session.scalars(
            select(PersonalNote)
            .where(PersonalNote.target_kind == kind, PersonalNote.target_id == target_id)
            .order_by(PersonalNote.updated_at.desc())
        )
    )


def all_notes(session: Session) -> list[tuple[PersonalNote, str | None]]:
    notes = session.scalars(select(PersonalNote).order_by(PersonalNote.updated_at.desc()))
    return [(n, target_label(session, n.target_kind, n.target_id)) for n in notes]


# --- Favourites ------------------------------------------------------------------------------


def toggle_favorite(session: Session, kind: str, raw_id: object) -> bool:
    tgt = target(session, kind, raw_id, FAVORITE_TARGETS)
    existing = session.scalar(
        select(Favorite).where(Favorite.kind == tgt.kind, Favorite.target_id == tgt.id)
    )
    if existing is not None:
        session.delete(existing)
        session.commit()
        return False
    session.add(Favorite(kind=tgt.kind, target_id=tgt.id))
    session.commit()
    return True


def is_favorite(session: Session, kind: str, target_id: int) -> bool:
    return (
        session.scalar(
            select(Favorite.id).where(Favorite.kind == kind, Favorite.target_id == target_id)
        )
        is not None
    )


def favorites(session: Session) -> list[Target]:
    items = []
    for fav in session.scalars(select(Favorite).order_by(Favorite.created_at.desc())):
        label = target_label(session, fav.kind, fav.target_id)
        if label is not None:
            items.append(Target(fav.kind, fav.target_id, label))
    return items


def forget_target(session: Session, kind: str, target_id: int) -> None:
    """Called when a document or conversation is deleted: drop its favourite mark."""
    session.execute(delete(Favorite).where(Favorite.kind == kind, Favorite.target_id == target_id))


# --- Learning items --------------------------------------------------------------------------


def create_learning(
    session: Session, title: str, notes: str, kind: str, raw_id: object
) -> LearningItem:
    tgt = target(session, kind, raw_id, NOTE_TARGETS)
    item = LearningItem(
        title=_text(title, "título")[:200],
        notes=(notes or "").strip()[:MAX_TEXT],
        target_kind=tgt.kind,
        target_id=tgt.id,
    )
    session.add(item)
    session.commit()
    return item


def set_learned(session: Session, item: LearningItem, learned: bool) -> None:
    item.status = "learned" if learned else "pending"
    item.learned_at = utcnow() if learned else None
    session.commit()


def learning_items(session: Session, status: str | None = None) -> list[LearningItem]:
    stmt = select(LearningItem).order_by(LearningItem.status.desc(), LearningItem.created_at)
    if status:
        stmt = stmt.where(LearningItem.status == status)
    return list(session.scalars(stmt))


_LEARNING_QUESTION = re.compile(
    r"\b(pendientes?|tengo|me queda|me quedan|me falta|me faltan|debo|deberia)\b.*\baprender\b"
)


def is_learning_question(question: str) -> bool:
    return bool(_LEARNING_QUESTION.search(normalize(question)))


# --- Unresolved questions --------------------------------------------------------------------


@dataclass(frozen=True)
class OpenQuestion:
    message_id: int
    conversation_id: int
    question: str
    asked_at: object


def unresolved_questions(session: Session, limit: int = 200) -> list[OpenQuestion]:
    """Assistant answers without evidence that the user has not marked as resolved."""
    answers = session.scalars(
        select(Message)
        .where(
            Message.role == "assistant",
            Message.status == "no_evidence",
            Message.resolved_at.is_(None),
        )
        .order_by(Message.created_at.desc())
        .limit(limit)
    ).all()
    result = []
    for answer in answers:
        question = session.scalar(
            select(Message)
            .where(
                Message.conversation_id == answer.conversation_id,
                Message.role == "user",
                Message.id < answer.id,
            )
            .order_by(Message.id.desc())
        )
        if question is not None:
            result.append(
                OpenQuestion(answer.id, answer.conversation_id, question.content, answer.created_at)
            )
    return result


def resolve_question(session: Session, message: Message) -> None:
    message.resolved_at = utcnow()
    session.commit()
