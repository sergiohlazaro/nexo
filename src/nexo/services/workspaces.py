"""Workspace lifecycle: create, edit, archive, delete, migrate, statistics."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nexo.ingestion.pipeline import EMBED_DOCUMENT
from nexo.search import semantic
from nexo.services import audit
from nexo.storage.db import utcnow
from nexo.storage.global_models import Area, Workspace, WorkspaceMembership
from nexo.storage.stores import WorkspaceHandle, WorkspaceStore
from nexo.storage.workspace_models import (
    STATUS_ERROR,
    STATUS_PENDING,
    STATUS_PROCESSING,
    Chunk,
    Document,
    DocumentVersion,
    Job,
)

log = logging.getLogger(__name__)


class WorkspaceError(ValueError):
    pass


def _clean(name: str, description: str) -> tuple[str, str]:
    name = (name or "").strip()
    if not name or len(name) > 120:
        raise WorkspaceError("El nombre es obligatorio y no puede superar 120 caracteres.")
    return name, (description or "").strip()[:2000]


def _area(session: Session, area_name: str) -> Area | None:
    area_name = (area_name or "").strip()[:80]
    if not area_name:
        return None
    area = session.scalar(select(Area).where(Area.name == area_name))
    if area is None:
        area = Area(name=area_name)
        session.add(area)
        session.flush()
    return area


def list_for_user(session: Session, user_id: int) -> list[Workspace]:
    return list(
        session.scalars(
            select(Workspace)
            .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
            .where(WorkspaceMembership.user_id == user_id, Workspace.status != "deleted")
            .order_by(Workspace.name)
        )
    )


def create(
    session: Session,
    store: WorkspaceStore,
    user_id: int,
    name: str,
    description: str = "",
    area_name: str = "",
) -> Workspace:
    name, description = _clean(name, description)
    ws_uuid = str(uuid.uuid4())
    workspace = Workspace(uuid=ws_uuid, name=name, description=description)
    workspace.area = _area(session, area_name)
    session.add(workspace)
    session.flush()
    session.add(WorkspaceMembership(user_id=user_id, workspace_id=workspace.id, role="owner"))
    try:
        store.create(ws_uuid)
    except Exception:
        store.destroy(ws_uuid)
        raise
    audit.record(session, "ws_create", user_id=user_id, workspace_id=workspace.id)
    return workspace


DEFAULT_NAME = "Conocimiento personal"
DEFAULT_DESCRIPTION = (
    "Tu espacio propio: apuntes, procedimientos y documentación que no son de ningún "
    "cliente. Crea un espacio aparte para cada cliente."
)


def create_default(session: Session, store: WorkspaceStore, user_id: int) -> Workspace:
    """The workspace every new user starts with."""
    return create(session, store, user_id, DEFAULT_NAME, DEFAULT_DESCRIPTION)


def update(
    session: Session, workspace: Workspace, name: str, description: str, area_name: str
) -> None:
    workspace.name, workspace.description = _clean(name, description)
    workspace.area = _area(session, area_name)


def set_archived(session: Session, workspace: Workspace, user_id: int, archived: bool) -> None:
    workspace.status = "archived" if archived else "active"
    workspace.archived_at = utcnow() if archived else None
    action = "ws_archive" if archived else "ws_unarchive"
    audit.record(session, action, user_id=user_id, workspace_id=workspace.id)


def delete(
    session: Session,
    store: WorkspaceStore,
    workspace: Workspace,
    user_id: int,
    confirm_name: str,
) -> None:
    if (confirm_name or "").strip() != workspace.name:
        raise WorkspaceError("El nombre no coincide. El espacio no se ha eliminado.")
    workspace.status = "deleted"
    workspace.deleted_at = utcnow()
    audit.record(session, "ws_delete", user_id=user_id, workspace_id=workspace.id)
    session.commit()
    store.destroy(workspace.uuid)


@dataclass
class UpgradeReport:
    upgraded: list[str] = field(default_factory=list)
    current: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def upgrade_all(session: Session, store: WorkspaceStore) -> UpgradeReport:
    """Migrate every non-deleted workspace; one failure does not stop the others."""
    report = UpgradeReport()
    for ws in session.scalars(select(Workspace).where(Workspace.status != "deleted")):
        try:
            changed = store.upgrade(ws.uuid)
        except Exception:
            log.exception("workspace migration failed ws=%s", ws.uuid)
            report.failed.append(ws.uuid)
            continue
        (report.upgraded if changed else report.current).append(ws.uuid)
    return report


@dataclass(frozen=True)
class WorkspaceStats:
    documents: int
    chunks: int
    in_progress: int
    errors: int
    recent: list[tuple[int, str, str]]  # (document_id, title, status)
    vectors: int = 0
    semantic_model: str | None = None
    embeddings_pending: int = 0


def stats(handle: WorkspaceHandle) -> WorkspaceStats:
    with handle.session() as s:
        live = select(DocumentVersion).join(Document).where(Document.deleted_at.is_(None))
        documents = s.scalar(
            select(func.count()).select_from(Document).where(Document.deleted_at.is_(None))
        )
        chunks = s.scalar(select(func.count()).select_from(Chunk))
        in_progress = s.scalar(
            select(func.count()).select_from(
                live.where(
                    DocumentVersion.status.in_([STATUS_PENDING, STATUS_PROCESSING])
                ).subquery()
            )
        )
        errors = s.scalar(
            select(func.count()).select_from(
                live.where(DocumentVersion.status == STATUS_ERROR).subquery()
            )
        )
        recent_rows = s.execute(
            select(Document.id, Document.title, DocumentVersion.status)
            .join(DocumentVersion)
            .where(Document.deleted_at.is_(None))
            .order_by(DocumentVersion.created_at.desc(), DocumentVersion.id.desc())
            .limit(5)
        ).all()
        info = semantic.index_info(s)
        vectors = semantic.vector_count(s)
        embeddings_pending = s.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.kind == EMBED_DOCUMENT, Job.status.in_(["pending", "running"]))
        )
    return WorkspaceStats(
        documents=documents or 0,
        chunks=chunks or 0,
        in_progress=in_progress or 0,
        errors=errors or 0,
        recent=[(r.id, r.title, r.status) for r in recent_rows],
        vectors=vectors,
        semantic_model=info.model if info else None,
        embeddings_pending=embeddings_pending or 0,
    )
