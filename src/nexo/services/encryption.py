"""Turn encryption on for an existing installation and manage access (ADR 0017)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.config import Settings
from nexo.crypto import keyring, primitives
from nexo.ingestion import storage
from nexo.jobs.worker import worker_alive
from nexo.services import audit
from nexo.services.auth import UserError, set_password, verify_password
from nexo.storage import db as dbmod
from nexo.storage.global_models import User
from nexo.storage.stores import UUID_RE

log = logging.getLogger("nexo.encryption")


class EncryptionError(RuntimeError):
    """Safe to show."""


@dataclass
class EnableReport:
    recovery_key: str
    workspaces: int = 0
    files: int = 0
    plain_leftovers: list[Path] = field(default_factory=list)


def _workspace_dirs(settings: Settings) -> list[Path]:
    base = settings.workspaces_dir
    if not base.is_dir():
        return []
    return sorted(
        d for d in base.iterdir() if UUID_RE.fullmatch(d.name) and (d / "workspace.db").is_file()
    )


def plain_leftovers(settings: Settings) -> list[Path]:
    """Unencrypted copies left by earlier versions: pre-migration copies and old backups."""
    found = [p for d in _workspace_dirs(settings) for p in d.glob("workspace.db.pre-*")]
    backups = settings.data_dir / "backups"
    if backups.is_dir():
        found += sorted(backups.glob("nexo-backup-*.tar.gz"))
    return found


def _encrypt_workspace(ws_dir: Path, master: bytes) -> int:
    db = ws_dir / "workspace.db"
    key = keyring.workspace_db_key(master, ws_dir.name)
    target = ws_dir / "workspace.db.cifrando"
    target.unlink(missing_ok=True)
    dbmod.export_with_key(db, None, target, key)
    for suffix in ("-wal", "-shm"):
        (ws_dir / f"workspace.db{suffix}").unlink(missing_ok=True)
    target.replace(db)
    files_key = keyring.files_key(master, ws_dir.name)
    count = 0
    files = ws_dir / "files"
    for original in sorted(files.rglob("*")) if files.is_dir() else []:
        if not original.is_file() or original.is_symlink() or primitives.is_encrypted(original):
            continue
        storage.encrypt_into(original, original, files_key, original.name)
        count += 1
    return count


def _encrypt_global(settings: Settings, master: bytes) -> None:
    db = settings.global_db_path
    target = db.with_name(f"{db.name}.cifrando")
    target.unlink(missing_ok=True)
    dbmod.export_with_key(db, None, target, keyring.global_db_raw_key(master))
    for suffix in ("-wal", "-shm"):
        db.with_name(f"{db.name}{suffix}").unlink(missing_ok=True)
    target.replace(db)
    keyring.mark_global_encrypted(settings)


def _finish_global(session: Session, settings: Settings, master: bytes) -> None:
    """Encrypt the global database last: the session's connections must be closed."""
    bind = session.get_bind()
    session.close()
    bind.dispose()  # type: ignore[union-attr]
    _encrypt_global(settings, master)


def enable(session: Session, settings: Settings, username: str, password: str) -> EnableReport:
    """Encrypt the workspaces, the originals and the global database (ADR 0017, 0018).
    On an installation encrypted before ADR 0018 it only encrypts the global database
    (the returned report then has no new recovery key). Closes `session`."""
    if keyring.global_encrypted(settings):
        raise EncryptionError("El cifrado ya está activado.")
    if worker_alive(settings):
        raise EncryptionError("Detén NEXO (`nexo serve`) antes de activar el cifrado.")
    user = verify_password(session, username, password)
    if user is None:
        raise EncryptionError("Usuario o contraseña incorrectos.")
    if keyring.enabled(settings):  # only the global database is still plain
        master = keyring.master_from_password(settings, user.username, password)
        if master is None:
            raise EncryptionError("Tu usuario no tiene acceso a los datos cifrados.")
        audit.record(session, "encryption_enable", user_id=user.id, scope="global")
        session.commit()
        _finish_global(session, settings, master)
        keyring.store_unlocked(settings, master)
        return EnableReport(recovery_key="", plain_leftovers=plain_leftovers(settings))
    master, recovery = keyring.create(settings, user.username, password)
    report = EnableReport(recovery_key=recovery)
    try:
        for ws_dir in _workspace_dirs(settings):
            report.files += _encrypt_workspace(ws_dir, master)
            report.workspaces += 1
        keyring.store_unlocked(settings, master)
        audit.record(session, "encryption_enable", user_id=user.id)
        session.commit()
        _finish_global(session, settings, master)
    except BaseException:
        log.exception("encryption failed; keyring kept so encrypted data stays readable")
        raise
    report.plain_leftovers = plain_leftovers(settings)
    return report


def add_user(session: Session, settings: Settings, username: str, password: str) -> None:
    master = keyring.master_key(settings)
    if master is None:
        raise EncryptionError("NEXO está bloqueado: inicia sesión en la web para desbloquearlo.")
    user = verify_password(session, username, password)
    if user is None:
        raise EncryptionError("Usuario o contraseña incorrectos.")
    keyring.add_user(settings, master, user.username, password)
    audit.record(session, "encryption_add_user", user_id=user.id)
    session.commit()


def recover(
    session: Session, settings: Settings, recovery_key: str, username: str, new_password: str
) -> None:
    """Forgotten password: the recovery key sets a new password and re-wraps the data key."""
    master = keyring.master_from_recovery(settings, recovery_key)
    if master is None:
        raise EncryptionError("La clave de recuperación no es correcta.")
    was_locked = keyring.is_locked(settings)
    keyring.store_unlocked(settings, master)  # the users table may be encrypted
    try:
        _reset_password(session, settings, master, username, new_password)
    finally:
        if was_locked:
            bind = session.get_bind()
            session.close()
            bind.dispose()  # type: ignore[union-attr]
            keyring.lock(settings)


def _reset_password(
    session: Session, settings: Settings, master: bytes, username: str, new_password: str
) -> None:
    user = session.scalar(select(User).where(User.username == username.strip()))
    if user is None:
        raise EncryptionError("No existe ese usuario.")
    try:
        set_password(session, user, new_password)
    except UserError as exc:
        raise EncryptionError(str(exc)) from exc
    keyring.add_user(settings, master, user.username, new_password)
    session.commit()
