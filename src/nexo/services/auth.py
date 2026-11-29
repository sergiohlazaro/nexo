"""Local user accounts: Argon2id hashing and login throttling (ADR 0014)."""

from __future__ import annotations

from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.services import audit
from nexo.storage.db import utcnow
from nexo.storage.global_models import User

MIN_PASSWORD_LENGTH = 12
MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=5)

_hasher = PasswordHasher()  # Argon2id with the library's recommended parameters
_DUMMY_HASH = _hasher.hash("contraseña-ficticia-para-igualar-tiempos")


class AuthError(Exception):
    """Login failure. The message is safe to show to the user."""


class UserError(ValueError):
    pass


def create_user(
    session: Session, username: str, password: str, *, allow_weak_password: bool = False
) -> User:
    """Create a local user. `allow_weak_password` skips the minimum length (only from
    the CLI, explicitly requested by the owner); the exception is audited."""
    username = username.strip()
    if not username or len(username) > 64:
        raise UserError("El nombre de usuario debe tener entre 1 y 64 caracteres.")
    if not password:
        raise UserError("La contraseña no puede estar vacía.")
    weak = len(password) < MIN_PASSWORD_LENGTH
    if weak and not allow_weak_password:
        raise UserError(f"La contraseña debe tener al menos {MIN_PASSWORD_LENGTH} caracteres.")
    if session.scalar(select(User).where(User.username == username)):
        raise UserError("Ya existe un usuario con ese nombre.")
    user = User(username=username, password_hash=_hasher.hash(password))
    session.add(user)
    session.flush()
    if weak:
        audit.record(session, "user_create", user_id=user.id, weak_password=True)
    else:
        audit.record(session, "user_create", user_id=user.id)
    return user


def authenticate(session: Session, username: str, password: str) -> User:
    """Return the user or raise AuthError. Records the attempt in the audit log."""
    generic = AuthError("Usuario o contraseña incorrectos.")
    user = session.scalar(select(User).where(User.username == username.strip()))
    now = utcnow()
    if user is None or not user.is_active:
        _verify(_DUMMY_HASH, password)  # similar timing for unknown users
        audit.record(session, "login", outcome="fail", reason="unknown_user")
        raise generic
    if user.locked_until and user.locked_until > now:
        audit.record(session, "login", user_id=user.id, outcome="fail", reason="locked")
        raise AuthError(
            "Acceso bloqueado temporalmente por demasiados intentos fallidos. "
            "Inténtalo de nuevo en unos minutos."
        )
    if not _verify(user.password_hash, password):
        user.failed_logins += 1
        if user.failed_logins >= MAX_FAILED_LOGINS:
            user.locked_until = now + LOCKOUT
            user.failed_logins = 0
        audit.record(session, "login", user_id=user.id, outcome="fail", reason="password")
        raise generic
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    if _hasher.check_needs_rehash(user.password_hash):
        user.password_hash = _hasher.hash(password)
    audit.record(session, "login", user_id=user.id)
    return user


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def verify_password(session: Session, username: str, password: str) -> User | None:
    """Check a password without the login side effects (CLI operations)."""
    user = session.scalar(select(User).where(User.username == username.strip()))
    if user is None or not _verify(user.password_hash, password):
        return None
    return user


def set_password(session: Session, user: User, password: str) -> None:
    if not password:
        raise UserError("La contraseña no puede estar vacía.")
    user.password_hash = _hasher.hash(password)
    user.failed_logins = 0
    user.locked_until = None
    audit.record(session, "password_reset", user_id=user.id)
