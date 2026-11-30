"""Knowledge base use cases for one workspace (ADR 0009).

Rules: what the model extracts is born `pending`; only the user verifies or rejects;
rejected facts are never re-proposed; facts whose only sources disappear become
`obsolete`; contradictions are flagged, never resolved automatically.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from nexo.knowledge.text import contains, normalize
from nexo.knowledge.vocabulary import CONFLICT_KEYS, ENTITY_TYPES, PREDICATES, VALUE
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import (
    Assertion,
    Chunk,
    Conflict,
    Document,
    DocumentVersion,
    Entity,
    Evidence,
)

if TYPE_CHECKING:
    from nexo.knowledge.extraction import Fact

LIVE = ("pending", "verified")
MAX_NAME = 200


class KnowledgeError(ValueError):
    """Invalid manual input. The message is shown to the user."""


# --- Entities and assertions -----------------------------------------------------------


def get_or_create_entity(session: Session, type_: str, name: str, origin: str) -> Entity:
    name = " ".join(name.split())[:MAX_NAME]
    key = normalize(name)
    entity = session.scalar(
        select(Entity).where(Entity.type == type_, Entity.normalized_name == key)
    )
    if entity is None:
        entity = Entity(type=type_, name=name, normalized_name=key, origin=origin)
        session.add(entity)
        session.flush()
    return entity


def create_entity(session: Session, type_: str, name: str) -> Entity:
    if type_ not in ENTITY_TYPES:
        raise KnowledgeError("Tipo de entidad no válido.")
    if not normalize(name):
        raise KnowledgeError("El nombre es obligatorio.")
    return get_or_create_entity(session, type_, name, "manual")


def _object_key(object_entity: Entity | None, value: str) -> str:
    return f"e:{object_entity.id}" if object_entity else f"v:{normalize(value)}"


def _get_or_create_assertion(
    session: Session,
    subject: Entity,
    predicate: str,
    object_entity: Entity | None,
    value: str,
    origin: str,
    status: str,
) -> Assertion:
    key = _object_key(object_entity, value)
    assertion = session.scalar(
        select(Assertion).where(
            Assertion.subject_id == subject.id,
            Assertion.predicate == predicate,
            Assertion.object_key == key,
        )
    )
    if assertion is None:
        assertion = Assertion(
            subject_id=subject.id,
            predicate=predicate,
            object_entity_id=object_entity.id if object_entity else None,
            object_value="" if object_entity else value[:300],
            object_key=key,
            origin=origin,
            review_status=status,
        )
        session.add(assertion)
        session.flush()
    return assertion


def _resolve_entity(session: Session, type_: str, name: str, allowed: tuple[str, ...]) -> Entity:
    """Reuse an entity with the same name and another type when that type is also valid
    in this position (the small model often hesitates between equipo/departamento…)."""
    key = normalize(name)
    existing = session.scalars(select(Entity).where(Entity.normalized_name == key)).all()
    exact = next((e for e in existing if e.type == type_), None)
    if exact is not None:
        return exact
    compatible = next((e for e in existing if e.type in allowed), None)
    if compatible is not None:
        return compatible
    return get_or_create_entity(session, type_, name, "extracted")


def record_extracted(
    session: Session, fact: Fact, chunk: Chunk, version: DocumentVersion
) -> Assertion:
    predicate = PREDICATES[fact.predicate]
    subject = _resolve_entity(session, fact.subject_type, fact.subject, predicate.subjects)
    target = (
        None
        if fact.obj_type == VALUE
        else _resolve_entity(session, fact.obj_type, fact.obj, predicate.objects)
    )
    assertion = _get_or_create_assertion(
        session, subject, fact.predicate, target, fact.obj, "extracted", "pending"
    )
    if assertion.review_status == "obsolete":
        # A live source supports it again: back to review (never straight to verified).
        assertion.review_status = "pending"
        assertion.note = ""
    quote_key = normalize(fact.quote)
    known = {(e.version_id, normalize(e.quote)) for e in assertion.evidence}
    if (version.id, quote_key) not in known:
        assertion.evidence.append(
            Evidence(
                document_id=version.document_id,
                version_id=version.id,
                chunk_id=chunk.id,
                quote=fact.quote,
                page=chunk.page,
                section_path=chunk.section_path,
            )
        )
    else:  # same quote, the chunk may have been reprocessed: keep the link current
        for e in assertion.evidence:
            if e.version_id == version.id and normalize(e.quote) == quote_key:
                e.chunk_id = chunk.id
    return assertion


def add_manual_assertion(
    session: Session, subject: Entity, predicate_key: str, target: str, target_type: str
) -> Assertion:
    predicate = PREDICATES.get(predicate_key)
    if predicate is None:
        raise KnowledgeError("Relación no válida.")
    if subject.type not in predicate.subjects or target_type not in predicate.objects:
        raise KnowledgeError(
            f"«{predicate.label}» no admite un {ENTITY_TYPES.get(subject.type, '').lower()} "
            "con ese tipo de destino."
        )
    target = " ".join((target or "").split())
    if not normalize(target):
        raise KnowledgeError("Indica el destino de la relación.")
    obj = (
        None
        if target_type == VALUE
        else get_or_create_entity(session, target_type, target, "manual")
    )
    assertion = _get_or_create_assertion(
        session, subject, predicate_key, obj, target, "manual", "verified"
    )
    if assertion.review_status != "verified":
        assertion.review_status = "verified"
        assertion.reviewed_at = utcnow()
    detect_conflicts(session, {assertion.id})
    return assertion


def set_review(session: Session, assertion: Assertion, status: str) -> None:
    if status not in ("verified", "rejected"):
        raise KnowledgeError("Estado de revisión no válido.")
    assertion.review_status = status
    assertion.reviewed_at = utcnow()


# --- Conflicts ---------------------------------------------------------------------------


def _sources(assertion: Assertion) -> set[str]:
    docs = {f"d:{e.document_id}" for e in assertion.evidence}
    return docs or {f"manual:{assertion.id}"}


# Words that make two approvals or responsibilities cumulative rather than exclusive
# ("además la Oficina de Accesos", "doble autorización", "en su ausencia…").
CUMULATIVE = (
    "ademas",
    "tambien",
    "junto con",
    "junto a",
    "conjuntamente",
    "doble",
    "ambos",
    "ambas",
    "en su ausencia",
    "en ausencia",
    "por delegacion",
    "delega",
)
HIERARCHY = ("pertenece_a", "depende_de")


def _end(assertion: Assertion, mode: str) -> str:
    """The end that differs between the two assertions of a possible conflict."""
    if mode == "by_object":
        return assertion.subject.name
    return assertion.object_entity.name if assertion.object_entity else assertion.object_value


def _compatible(session: Session, a: Assertion, b: Assertion, mode: str) -> bool:
    """Heuristics for legitimate multiple values (not a contradiction):
    - a source of one of them also names the other (joint or sequential approval);
    - a quote says it is cumulative ("además", "también", "doble autorización"…);
    - one subject belongs to or depends on the other (delegation in the hierarchy)."""
    for this, other in ((a, b), (b, a)):
        name = _end(other, mode)
        for ev in this.evidence:
            chunk = session.get(Chunk, ev.chunk_id)
            if chunk is not None and contains(normalize(chunk.text), name):
                return True
            quote = f" {normalize(ev.quote)} "
            if any(f" {cue} " in quote for cue in CUMULATIVE):
                return True
    if mode == "by_object":
        linked = session.scalar(
            select(Assertion.id).where(
                Assertion.predicate.in_(HIERARCHY),
                Assertion.review_status.in_(LIVE),
                or_(
                    and_(
                        Assertion.subject_id == a.subject_id,
                        Assertion.object_entity_id == b.subject_id,
                    ),
                    and_(
                        Assertion.subject_id == b.subject_id,
                        Assertion.object_entity_id == a.subject_id,
                    ),
                ),
            )
        )
        if linked is not None:
            return True
    return False


def detect_conflicts(session: Session, assertion_ids: set[int]) -> int:
    created = 0
    for assertion_id in sorted(assertion_ids):
        a = session.get(Assertion, assertion_id)
        mode = CONFLICT_KEYS.get(a.predicate) if a else None
        if a is None or mode is None or a.review_status not in LIVE:
            continue
        stmt = select(Assertion).where(
            Assertion.predicate == a.predicate,
            Assertion.id != a.id,
            Assertion.review_status.in_(LIVE),
        )
        if mode == "by_object":
            stmt = stmt.where(
                Assertion.object_key == a.object_key, Assertion.subject_id != a.subject_id
            )
        else:
            stmt = stmt.where(
                Assertion.subject_id == a.subject_id, Assertion.object_key != a.object_key
            )
        for b in session.scalars(stmt):
            if _sources(a) & _sources(b):
                continue  # same document: not a contradiction between sources
            if _compatible(session, a, b, mode):
                continue
            low, high = sorted((a.id, b.id))
            exists = session.scalar(
                select(Conflict.id).where(
                    Conflict.assertion_a_id == low, Conflict.assertion_b_id == high
                )
            )
            if exists is None:
                session.add(Conflict(kind=a.predicate, assertion_a_id=low, assertion_b_id=high))
                created += 1
    session.flush()
    return created


def resolve_conflict(session: Session, conflict: Conflict, decision: str) -> None:
    """decision: 'a' keeps A, 'b' keeps B, 'both' keeps both (not a contradiction)."""
    if decision not in ("a", "b", "both"):
        raise KnowledgeError("Decisión no válida.")
    keep = {"a": [conflict.assertion_a], "b": [conflict.assertion_b]}.get(
        decision, [conflict.assertion_a, conflict.assertion_b]
    )
    for assertion in (conflict.assertion_a, conflict.assertion_b):
        set_review(session, assertion, "verified" if assertion in keep else "rejected")
    conflict.status = "resolved"
    conflict.resolution = {"a": "Se mantiene A", "b": "Se mantiene B", "both": "Ambas válidas"}[
        decision
    ]
    conflict.resolved_at = utcnow()


# --- Obsolescence ----------------------------------------------------------------------------


def mark_obsolete_for_versions(session: Session, version_ids: list[int]) -> int:
    """Facts whose evidence only comes from these versions (deleted or superseded) and
    from no other live source become `obsolete` for review."""
    if not version_ids:
        return 0
    affected = session.scalars(
        select(Assertion)
        .join(Evidence)
        .where(Evidence.version_id.in_(version_ids), Assertion.review_status.in_(LIVE))
        .distinct()
    ).all()
    live_versions = set(
        session.scalars(
            select(DocumentVersion.id)
            .join(Document)
            .where(Document.deleted_at.is_(None), DocumentVersion.superseded_at.is_(None))
        )
    )
    changed = 0
    for assertion in affected:
        if any(e.version_id in live_versions for e in assertion.evidence):
            continue
        assertion.review_status = "obsolete"
        assertion.note = "Su fuente se eliminó o fue sustituida por una versión nueva."
        changed += 1
    return changed


def relink_to_version(
    session: Session, old_version_ids: list[int], version: DocumentVersion, chunks: list[Chunk]
) -> int:
    """When a new version is processed, evidence (and guide steps) whose quote appears in
    a fragment of the new version get a link to it, so unchanged facts stay current."""
    from nexo.storage.workspace_models import ProcedureStep

    texts = [(c, normalize(c.text)) for c in chunks]
    relinked = 0
    for ev in session.scalars(
        select(Evidence).where(Evidence.version_id.in_(old_version_ids))
    ).all():
        chunk = next((c for c, t in texts if contains(t, ev.quote)), None)
        if chunk is None:
            continue
        exists = session.scalar(
            select(Evidence.id).where(
                Evidence.assertion_id == ev.assertion_id,
                Evidence.version_id == version.id,
                Evidence.quote == ev.quote,
            )
        )
        if exists is None:
            session.add(
                Evidence(
                    assertion_id=ev.assertion_id,
                    document_id=version.document_id,
                    version_id=version.id,
                    chunk_id=chunk.id,
                    quote=ev.quote,
                    page=chunk.page,
                    section_path=chunk.section_path,
                )
            )
            relinked += 1
    for step in session.scalars(
        select(ProcedureStep).where(ProcedureStep.version_id.in_(old_version_ids))
    ).all():
        chunk = next((c for c, t in texts if step.quote and contains(t, step.quote)), None)
        if chunk is not None:
            step.version_id, step.chunk_id = version.id, chunk.id
            step.page, step.section_path = chunk.page, chunk.section_path
    session.flush()
    return relinked


# --- Queries for pages ---------------------------------------------------------------------


@dataclass
class EntityRow:
    entity: Entity
    relations: int


def list_entities(
    session: Session, types: tuple[str, ...] | None = None, query: str = ""
) -> list[EntityRow]:
    stmt = select(Entity).order_by(Entity.type, Entity.name)
    if types:
        stmt = stmt.where(Entity.type.in_(types))
    entities = list(session.scalars(stmt))
    if query.strip():
        q = normalize(query)
        entities = [e for e in entities if q in e.normalized_name]
    counts: dict[int, int] = defaultdict(int)
    rows = session.execute(
        select(Assertion.subject_id, Assertion.object_entity_id).where(
            Assertion.review_status.in_(LIVE)
        )
    ).all()
    for subject_id, object_id in rows:
        counts[subject_id] += 1
        if object_id:
            counts[object_id] += 1
    return [EntityRow(e, counts.get(e.id, 0)) for e in entities]


def type_counts(session: Session) -> dict[str, int]:
    return dict(session.execute(select(Entity.type, func.count()).group_by(Entity.type)).all())


@dataclass
class RelationGroup:
    label: str
    items: list[Assertion] = field(default_factory=list)


def entity_relations(
    session: Session, entity: Entity
) -> tuple[list[RelationGroup], list[RelationGroup]]:
    """(outgoing, incoming) grouped by predicate, rejected facts excluded."""
    shown = ("pending", "verified", "obsolete")
    outgoing: dict[str, RelationGroup] = {}
    for a in session.scalars(
        select(Assertion)
        .where(Assertion.subject_id == entity.id, Assertion.review_status.in_(shown))
        .order_by(Assertion.predicate, Assertion.id)
    ):
        outgoing.setdefault(a.predicate, RelationGroup(PREDICATES[a.predicate].label)).items.append(
            a
        )
    incoming: dict[str, RelationGroup] = {}
    for a in session.scalars(
        select(Assertion)
        .where(Assertion.object_entity_id == entity.id, Assertion.review_status.in_(shown))
        .order_by(Assertion.predicate, Assertion.id)
    ):
        incoming.setdefault(
            a.predicate, RelationGroup(PREDICATES[a.predicate].inverse_label)
        ).items.append(a)
    return list(outgoing.values()), list(incoming.values())


def assertions_by_status(session: Session, status: str, limit: int = 300) -> list[Assertion]:
    return list(
        session.scalars(
            select(Assertion)
            .where(Assertion.review_status == status)
            .order_by(Assertion.updated_at.desc(), Assertion.id.desc())
            .limit(limit)
        )
    )


def open_conflicts(session: Session) -> list[Conflict]:
    return list(
        session.scalars(select(Conflict).where(Conflict.status == "open").order_by(Conflict.id))
    )


@dataclass
class Gaps:
    activities_without_owner: list[Entity]
    people_without_team: list[Entity]
    tools_without_owner: list[Entity]

    @property
    def total(self) -> int:
        return (
            len(self.activities_without_owner)
            + len(self.people_without_team)
            + len(self.tools_without_owner)
        )


def gaps(session: Session) -> Gaps:
    live = Assertion.review_status.in_(LIVE)

    def missing(types: tuple[str, ...], condition) -> list[Entity]:  # type: ignore[no-untyped-def]
        return list(
            session.scalars(
                select(Entity)
                .where(Entity.type.in_(types), ~Entity.id.in_(condition))
                .order_by(Entity.name)
            )
        )

    owned_activities = select(Assertion.object_entity_id).where(
        live,
        Assertion.predicate.in_(["responsable_de", "aprueba"]),
        Assertion.object_entity_id.isnot(None),
    )
    with_team = select(Assertion.subject_id).where(live, Assertion.predicate == "pertenece_a")
    owned_tools = select(Assertion.object_entity_id).where(
        live,
        Assertion.predicate.in_(["responsable_de", "gestiona"]),
        Assertion.object_entity_id.isnot(None),
    )
    return Gaps(
        activities_without_owner=missing(("proceso", "procedimiento"), owned_activities),
        people_without_team=missing(("persona",), with_team),
        tools_without_owner=missing(("herramienta",), owned_tools),
    )


def document_assertion_count(session: Session, document_id: int) -> int:
    return (
        session.scalar(
            select(func.count(func.distinct(Evidence.assertion_id))).where(
                Evidence.document_id == document_id
            )
        )
        or 0
    )


# --- Structured retrieval for the assistant -----------------------------------------------


def structured_chunk_ids(session: Session, question: str, limit: int = 8) -> list[int]:
    """Evidence fragments of *verified* facts about entities named in the question."""
    text = normalize(question)
    if not text:
        return []
    named = [
        e.id
        for e in session.scalars(select(Entity))
        if len(e.normalized_name) >= 4 and contains(text, e.name)
    ]
    if not named:
        return []
    evidence = session.execute(
        select(Evidence.chunk_id)
        .join(Assertion, Assertion.id == Evidence.assertion_id)
        .join(Chunk, Chunk.id == Evidence.chunk_id)
        .join(DocumentVersion, DocumentVersion.id == Chunk.version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            Assertion.review_status == "verified",
            or_(Assertion.subject_id.in_(named), Assertion.object_entity_id.in_(named)),
            Document.deleted_at.is_(None),
            DocumentVersion.superseded_at.is_(None),
        )
        .order_by(Assertion.id, Evidence.id)
    ).scalars()
    seen: list[int] = []
    for chunk_id in evidence:
        if chunk_id not in seen:
            seen.append(chunk_id)
        if len(seen) >= limit:
            break
    return seen
