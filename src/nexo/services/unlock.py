"""Logging in while the encrypted global database is locked (ADR 0018).

The users table lives in the encrypted global database, so while NEXO is locked the
password is checked by unwrapping the data key (Argon2id, as slow as the normal check).
Failed attempts cannot be written to the audit trail yet: they are counted, and kept
as pending events, in `login-attempts.json` (0600, no passwords, users named only by a
hash) and moved to the audit trail at the next successful unlock.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.config import Settings
from nexo.crypto import keyring
from nexo.crypto import primitives as p
from nexo.services import audit
from nexo.services.auth import LOCKOUT, MAX_FAILED_LOGINS, AuthError
from nexo.storage.global_models import User

ATTEMPTS = "login-attempts.json"
MAX_PENDING = 200
GENERIC = "Usuario o contraseña incorrectos."
LOCKED = (
    "Acceso bloqueado temporalmente por demasiados intentos fallidos. "
    "Inténtalo de nuevo en unos minutos."
)


def _tag(username: str) -> str:
    return hashlib.sha256(username.strip().encode()).hexdigest()[:32]


def _path(settings: Settings):  # type: ignore[no-untyped-def]
    return settings.data_dir / ATTEMPTS


def _load(settings: Settings) -> dict:
    try:
        data = json.loads(_path(settings).read_text())
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("users", {})
    data.setdefault("pending", [])
    return data


def _save(settings: Settings, data: dict) -> None:
    path = _path(settings)
    tmp = path.with_name(f".{ATTEMPTS}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh)
    tmp.replace(path)


def _event(data: dict, tag: str, reason: str) -> None:
    at = datetime.now(UTC).isoformat(timespec="seconds")
    data["pending"] = (data["pending"] + [{"tag": tag, "reason": reason, "at": at}])[-MAX_PENDING:]


def unlock_with_password(settings: Settings, username: str, password: str) -> None:
    """Unlock NEXO with a user's password or raise AuthError (safe to show)."""
    tag = _tag(username)
    data = _load(settings)
    entry = data["users"].get(tag) or {"failed": 0, "until": 0}
    now = time.time()
    if entry.get("until", 0) > now:
        _event(data, tag, "locked")
        _save(settings, data)
        raise AuthError(LOCKED)
    ring = keyring.load(settings)
    name = f"user:{username.strip()}"
    if name in ring.get("wraps", {}):
        master = keyring.unwrap(ring, name, password)
    else:  # similar timing for unknown users
        p.derive_key(password, os.urandom(16), p.KdfParams(**ring["kdf"]))
        master = None
    if master is None:
        entry["failed"] = int(entry.get("failed", 0)) + 1
        if entry["failed"] >= MAX_FAILED_LOGINS:
            entry = {"failed": 0, "until": now + LOCKOUT.total_seconds()}
        data["users"][tag] = entry
        _event(data, tag, "password")
        _save(settings, data)
        raise AuthError(GENERIC)
    keyring.store_unlocked(settings, master)
    data["users"].pop(tag, None)
    _save(settings, data)


def flush_pending(settings: Settings, session: Session) -> int:
    """Move the attempts made while locked to the audit trail. Returns how many."""
    data = _load(settings)
    pending = data["pending"]
    if not pending:
        return 0
    users = {_tag(u.username): u.id for u in session.scalars(select(User))}
    for item in pending:
        audit.record(
            session,
            "login",
            user_id=users.get(item.get("tag", "")),
            outcome="fail",
            reason=f"while_locked:{item.get('reason', '')}"[:40],
            at=str(item.get("at", ""))[:32],
        )
    data["pending"] = []
    with contextlib.suppress(OSError):
        _save(settings, data)
    return len(pending)
