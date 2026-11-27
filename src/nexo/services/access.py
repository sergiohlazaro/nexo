"""Workspace authorization. This is the single place where a request becomes a
`WorkspaceHandle`; retrieval and document services only ever receive that handle
(authorization before retrieval, never filtering afterwards)."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.storage.global_models import Workspace, WorkspaceMembership
from nexo.storage.stores import UUID_RE

Action = Literal["read", "write", "admin"]


class AccessDeniedError(Exception):
    """The workspace exists and is visible, but the action is not allowed."""


class NotVisibleError(LookupError):
    """Unknown, deleted, or not a member: indistinguishable on purpose (404)."""


def authorize(session: Session, user_id: int, ws_uuid: str, action: Action) -> Workspace:
    if not UUID_RE.fullmatch(ws_uuid or ""):
        raise NotVisibleError(ws_uuid)
    row = session.execute(
        select(Workspace, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(
            Workspace.uuid == ws_uuid,
            Workspace.status != "deleted",
            WorkspaceMembership.user_id == user_id,
        )
    ).first()
    if row is None:
        raise NotVisibleError(ws_uuid)
    workspace, role = row
    if action == "write" and workspace.status != "active":
        raise AccessDeniedError("El espacio está archivado: desarchívalo para modificarlo.")
    if action == "admin" and role != "owner":
        raise AccessDeniedError("Solo el propietario puede administrar este espacio.")
    return workspace
