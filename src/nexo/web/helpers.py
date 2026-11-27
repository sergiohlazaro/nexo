"""Shared helpers for views: context access and the workspace authorization decorator."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps
from typing import TYPE_CHECKING, Any

from flask import abort, current_app, g, session

from nexo.services import access
from nexo.services.access import AccessDeniedError, NotVisibleError
from nexo.storage.stores import WorkspaceNeedsMigrationError, WorkspaceNotFoundError

if TYPE_CHECKING:
    from nexo import NexoContext


def nexo() -> NexoContext:
    return current_app.extensions["nexo"]


def workspace_view(action: access.Action = "read") -> Callable[..., Any]:
    """Authorize the workspace in the URL *before* anything touches its data, then
    pass the view the Workspace row, a handle bound to that single database and a
    session on it."""

    def decorator(view: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view)
        def wrapper(ws_uuid: str, **kwargs: Any) -> Any:
            try:
                workspace = access.authorize(g.gdb, g.user.id, ws_uuid, action)
            except NotVisibleError:
                abort(404)
            except AccessDeniedError as exc:
                abort(403, description=str(exc))
            try:
                handle = nexo().workspace_store.open(workspace.uuid)
            except WorkspaceNeedsMigrationError:
                abort(503, description="migration")
            except WorkspaceNotFoundError:
                abort(404)
            g.workspace = workspace
            g.wdb = handle.session()
            if workspace.status == "active":
                session["active_ws"] = workspace.uuid
            return view(workspace, handle, g.wdb, **kwargs)

        return wrapper

    return decorator
