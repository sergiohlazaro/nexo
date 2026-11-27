"""Security audit trail in the global database. Never store document content here."""

from __future__ import annotations

import json
import logging

from sqlalchemy.orm import Session

from nexo.storage.global_models import AuditEvent

log = logging.getLogger("nexo.audit")


def record(
    session: Session,
    action: str,
    *,
    user_id: int | None = None,
    workspace_id: int | None = None,
    outcome: str = "ok",
    **detail: str | int | None,
) -> None:
    session.add(
        AuditEvent(
            action=action,
            user_id=user_id,
            workspace_id=workspace_id,
            outcome=outcome,
            detail_json=json.dumps(detail, ensure_ascii=False),
        )
    )
    log.info("audit action=%s outcome=%s user=%s ws=%s", action, outcome, user_id, workspace_id)
