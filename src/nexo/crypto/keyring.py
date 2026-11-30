"""The installation's data key: generated once, stored only wrapped, unlocked at login.

`keyring.json` (in NEXO_DATA_DIR, 0600) holds the data key wrapped with each user's
password and with a recovery key (Argon2id → AES-GCM). While NEXO is unlocked the raw key
lives in a 0600 file on a memory filesystem (/run/user/<uid> or /dev/shm), like
ssh-agent: the web, the worker and the scheduled backup read it there. Logging out, `nexo
lock` or a reboot removes it.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import secrets
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from nexo.config import Settings
from nexo.crypto import primitives as p

KEYRING = "keyring.json"
WRAP_CONTEXT = b"nexo/keyring/v1"
RECOVERY = "recovery"


class LockedError(RuntimeError):
    """Encryption is enabled and NEXO is locked."""


class KeyringError(ValueError):
    """Safe to show."""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode())


def keyring_path(settings: Settings) -> Path:
    return settings.data_dir / KEYRING


def enabled(settings: Settings) -> bool:
    return keyring_path(settings).is_file()


def load(settings: Settings) -> dict:
    try:
        return json.loads(keyring_path(settings).read_text())
    except FileNotFoundError as exc:
        raise KeyringError("El cifrado no está activado.") from exc


def _save(settings: Settings, data: dict) -> None:
    path = keyring_path(settings)
    tmp = path.with_name(f".{KEYRING}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh, indent=2)
    tmp.replace(path)


def _params(data: dict) -> p.KdfParams:
    return p.KdfParams(**data["kdf"])


def _wrap(master: bytes, secret: str, params: p.KdfParams) -> dict:
    salt = os.urandom(16)
    nonce, sealed = p.seal(p.derive_key(secret, salt, params), master, WRAP_CONTEXT)
    return {"salt": _b64(salt), "nonce": _b64(nonce), "key": _b64(sealed)}


def unwrap(data: dict, name: str, secret: str) -> bytes | None:
    wrap = data.get("wraps", {}).get(name)
    if wrap is None:
        return None
    kek = p.derive_key(secret, _unb64(wrap["salt"]), _params(data))
    try:
        master = p.unseal(kek, _unb64(wrap["nonce"]), _unb64(wrap["key"]), WRAP_CONTEXT)
    except p.DecryptionError:
        return None
    return master if p.same(p.key_id(master), data["key_id"]) else None


def new_recovery_key() -> str:
    raw = secrets.token_hex(16).upper()  # 128 bits, printable
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def normal_recovery(text: str) -> str:
    return "".join(ch for ch in text.upper() if ch in "0123456789ABCDEF")


def create(settings: Settings, username: str, password: str) -> tuple[bytes, str]:
    """Create the keyring. Returns (data key, recovery key to show once)."""
    if enabled(settings):
        raise KeyringError("El cifrado ya está activado.")
    master = secrets.token_bytes(p.KEY_BYTES)
    recovery = new_recovery_key()
    params = p.DEFAULT_KDF
    data = {
        "version": 1,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "key_id": p.key_id(master),
        "kdf": asdict(params),
        "wraps": {
            f"user:{username}": _wrap(master, password, params),
            RECOVERY: _wrap(master, normal_recovery(recovery), params),
        },
    }
    settings.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    _save(settings, data)
    return master, recovery


def add_user(settings: Settings, master: bytes, username: str, password: str) -> None:
    data = load(settings)
    data["wraps"][f"user:{username}"] = _wrap(master, password, _params(data))
    _save(settings, data)


def remove_user(settings: Settings, username: str) -> None:
    data = load(settings)
    data["wraps"].pop(f"user:{username}", None)
    _save(settings, data)


def master_from_password(settings: Settings, username: str, password: str) -> bytes | None:
    return unwrap(load(settings), f"user:{username}", password)


def master_from_recovery(settings: Settings, recovery: str) -> bytes | None:
    return unwrap(load(settings), RECOVERY, normal_recovery(recovery))


# --- Unlocked state ---------------------------------------------------------------------


def runtime_dir(settings: Settings) -> Path:
    if settings.runtime_dir is not None:
        return settings.runtime_dir
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg and Path(xdg).is_dir() and os.access(xdg, os.W_OK):
        return Path(xdg) / "nexo"
    # Predictable name on a shared tmpfs: _private_dir() refuses it unless we own it.
    return Path("/dev/shm") / f"nexo-{os.getuid()}"  # noqa: S108


def _private_dir(settings: Settings) -> Path:
    folder = runtime_dir(settings)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = folder.lstat()
    if folder.is_symlink() or info.st_uid != os.getuid():
        raise KeyringError("El directorio temporal de la clave no es seguro.")
    folder.chmod(0o700)
    return folder


def _unlock_file(settings: Settings) -> Path:
    tag = hashlib.sha256(str(settings.data_dir.resolve()).encode()).hexdigest()[:16]
    return runtime_dir(settings) / f"{tag}.key"


def store_unlocked(settings: Settings, master: bytes) -> None:
    _private_dir(settings)
    path = _unlock_file(settings)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(master.hex())
    tmp.replace(path)


def lock(settings: Settings) -> None:
    with contextlib.suppress(FileNotFoundError):
        _unlock_file(settings).unlink()


def master_key(settings: Settings) -> bytes | None:
    """The unlocked data key, None if locked. Raises nothing."""
    if not enabled(settings):
        return None
    try:
        path = _unlock_file(settings)
        if path.is_symlink() or path.stat().st_uid != os.getuid():
            return None
        raw = bytes.fromhex(path.read_text().strip())
        expected = load(settings)["key_id"]
    except (OSError, ValueError, KeyError):
        return None
    return raw if p.same(p.key_id(raw), expected) else None


def is_locked(settings: Settings) -> bool:
    return enabled(settings) and master_key(settings) is None


def unlock(settings: Settings, username: str, password: str) -> bool:
    """Unlock with a user's password (called at login). True if unlocked now."""
    if not enabled(settings):
        return False
    master = master_from_password(settings, username, password)
    if master is None:
        return False
    store_unlocked(settings, master)
    return True


# --- Purpose keys -----------------------------------------------------------------------


def require_master(settings: Settings) -> bytes:
    master = master_key(settings)
    if master is None:
        raise LockedError("NEXO está bloqueado: inicia sesión para desbloquear los datos.")
    return master


def global_encrypted(settings: Settings) -> bool:
    """The global database is encrypted too (ADR 0018). False for keyrings created
    before that, until `nexo encryption enable` converts it."""
    if not enabled(settings):
        return False
    try:
        return bool(load(settings).get("global_db"))
    except (KeyringError, ValueError):
        return False


def mark_global_encrypted(settings: Settings) -> None:
    data = load(settings)
    data["global_db"] = True
    _save(settings, data)


def global_db_raw_key(master: bytes) -> str:
    return f"x'{p.subkey(master, 'nexo/global-db').hex()}'"


def global_db_key(settings: Settings) -> str | None:
    """`PRAGMA key` for the global database: None while it is plain; raises LockedError
    when it is encrypted and NEXO is locked, so no connection opens."""
    if not global_encrypted(settings):
        return None
    return global_db_raw_key(require_master(settings))


def workspace_db_key(master: bytes, ws_uuid: str) -> str:
    """Value for `PRAGMA key` (raw key, no SQLCipher KDF)."""
    return f"x'{p.subkey(master, f'nexo/workspace-db/{ws_uuid}').hex()}'"


def files_key(master: bytes, ws_uuid: str) -> bytes:
    return p.subkey(master, f"nexo/workspace-files/{ws_uuid}")


def backup_key(master: bytes) -> bytes:
    return p.subkey(master, "nexo/backup")
