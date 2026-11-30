"""Full backups of NEXO_DATA_DIR (criterion 7.4, encrypted since ADR 0017).

A backup (`nexo-backup-*.nexobak`) is a small tar with two members:
- `keyring.json`: the installation's keyring (data key wrapped with each user's password
  and the recovery key), so a backup can be restored on a new machine;
- `datos.enc`: an AES-256-GCM stream (key derived from the data key) of a tar.gz with a
  manifest of SHA-256 hashes, the global database and every workspace database (still
  SQLCipher-encrypted) and the originals (still encrypted).
Backups require encryption to be enabled and NEXO to be unlocked; they can be taken while
NEXO runs (SQLite online backup API).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from nexo import __version__
from nexo.config import Settings
from nexo.crypto import keyring, primitives
from nexo.storage import archive, db, migrations
from nexo.storage.stores import UUID_RE

log = logging.getLogger("nexo.backup")
FORMAT = "nexo-backup"
PREFIX = "nexo-backup-"
SUFFIX = ".nexobak"
DEFAULT_KEEP = 7
HEADER = b"nexo-backup/v2"


class BackupError(RuntimeError):
    """Safe to show."""


@dataclass
class VerifyReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    workspaces: int = 0
    files: int = 0
    created_at: str = ""


def backups_dir(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def list_backups(settings: Settings) -> list[Path]:
    folder = backups_dir(settings)
    if not folder.is_dir():
        return []
    return sorted(folder.glob(f"{PREFIX}*{SUFFIX}"), reverse=True)


def _workspace_dirs(settings: Settings) -> list[Path]:
    base = settings.workspaces_dir
    if not base.is_dir():
        return []
    return sorted(
        d for d in base.iterdir() if UUID_RE.fullmatch(d.name) and (d / "workspace.db").is_file()
    )


def _master(settings: Settings) -> bytes:
    if not keyring.enabled(settings):
        raise BackupError(
            "Las copias van siempre cifradas: activa antes el cifrado con `nexo encryption enable`."
        )
    master = keyring.master_key(settings)
    if master is None:
        raise BackupError("NEXO está bloqueado: inicia sesión o ejecuta `nexo unlock`.")
    return master


def create(settings: Settings, keep: int = DEFAULT_KEEP, dest_dir: Path | None = None) -> Path:
    master = _master(settings)
    if not settings.global_db_path.is_file():
        raise BackupError("No hay datos que copiar: la base global no existe.")
    folder = dest_dir or backups_dir(settings)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    settings.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    with tempfile.TemporaryDirectory(dir=settings.tmp_dir, prefix="backup-") as staging:
        stage = Path(staging)
        gkey = keyring.global_db_raw_key(master) if keyring.global_encrypted(settings) else None
        global_snap = db.snapshot(settings.global_db_path, stage / "nexo.db", gkey)
        entries: list[archive.Entry] = [("nexo.db", global_snap)]
        workspaces = []
        for ws_dir in _workspace_dirs(settings):
            key = keyring.workspace_db_key(master, ws_dir.name)
            snap = db.snapshot(ws_dir / "workspace.db", stage / f"{ws_dir.name}.db", key)
            entries.append((f"workspaces/{ws_dir.name}/workspace.db", snap))
            files = ws_dir / "files"
            for original in sorted(files.rglob("*")) if files.is_dir() else []:
                if original.is_file() and not original.is_symlink():
                    rel = original.relative_to(ws_dir).as_posix()
                    entries.append((f"workspaces/{ws_dir.name}/{rel}", original))
            workspaces.append(
                {"uuid": ws_dir.name, "revision": migrations.current_revision(snap, key)}
            )
        manifest = {
            "format": FORMAT,
            "version": 2,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "nexo_version": __version__,
            "global_revision": migrations.current_revision(global_snap, gkey),
            "workspaces": workspaces,
        }
        inner = archive.write(
            stage / "datos.enc", manifest, entries, encrypt=(keyring.backup_key(master), HEADER)
        )
        path = _pack(folder / f"{PREFIX}{stamp}{SUFFIX}", keyring.keyring_path(settings), inner)
    log.info("backup created workspaces=%s entries=%s", len(workspaces), len(entries))
    if dest_dir is None:
        for old in list_backups(settings)[max(keep, 1) :]:
            old.unlink(missing_ok=True)
    return path


def _pack(dest: Path, keyring_file: Path, inner: Path) -> Path:
    tmp = dest.with_name(f".{dest.name}.parcial")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w") as tar:
            for name, path in (("keyring.json", keyring_file), ("datos.enc", inner)):
                info = tarfile.TarInfo(name)
                info.size, info.mode = path.stat().st_size, 0o600
                with path.open("rb") as fh:
                    tar.addfile(info, fh)
        tmp.replace(dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dest


def _unpack(path: Path, stage: Path) -> tuple[dict, Path]:
    """Return (keyring data, path of the encrypted inner archive)."""
    try:
        with tarfile.open(path, mode="r:") as tar:
            members = {m.name: m for m in tar.getmembers()}
            if set(members) != {"keyring.json", "datos.enc"} or not all(
                m.isreg() for m in members.values()
            ):
                raise BackupError("El fichero no es una copia de NEXO válida.")
            ring = json.loads(tar.extractfile(members["keyring.json"]).read())
            inner = stage / "datos.enc"
            fd = os.open(inner, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out:
                shutil.copyfileobj(tar.extractfile(members["datos.enc"]), out)
    except (tarfile.TarError, OSError, ValueError, EOFError) as exc:
        raise BackupError("El fichero no es una copia de NEXO válida.") from exc
    return ring, inner


def _master_for(ring: dict, settings: Settings, username: str | None, secret: str | None) -> bytes:
    """Data key of a backup: the unlocked one if it is the same installation, otherwise
    from a user's password or the recovery key."""
    current = keyring.master_key(settings)
    if current is not None and primitives.same(primitives.key_id(current), ring.get("key_id", "")):
        return current
    if secret:
        name = f"user:{username}" if username else keyring.RECOVERY
        value = (
            secret if username else "".join(c for c in secret.upper() if c in "0123456789ABCDEF")
        )
        master = keyring.unwrap(ring, name, value)
        if master is not None:
            return master
    raise BackupError("No se puede abrir la copia: contraseña o clave de recuperación incorrecta.")


def _verify_inner(inner: Path, master: bytes, tmp_dir: Path) -> tuple[VerifyReport, dict]:
    try:
        with archive.decrypted(inner, keyring.backup_key(master), tmp_dir) as (plain, header):
            if header != HEADER:
                return VerifyReport(ok=False, errors=["La copia no es del tipo esperado."]), {}
            report = archive.verify(plain, FORMAT)
    except primitives.DecryptionError as exc:
        return VerifyReport(ok=False, errors=[str(exc)]), {}
    manifest = report.manifest if isinstance(report.manifest, dict) else {}
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    errors = list(report.errors)
    if report.ok and "nexo.db" not in files:
        errors.append("La copia no contiene la base global.")
    return (
        VerifyReport(
            ok=not errors,
            errors=errors,
            workspaces=len(manifest.get("workspaces") or []),
            files=sum(1 for n in files if "/files/" in n),
            created_at=str(manifest.get("created_at", "")),
        ),
        manifest,
    )


def verify(
    path: Path, settings: Settings, username: str | None = None, secret: str | None = None
) -> VerifyReport:
    settings.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=settings.tmp_dir, prefix="verify-") as staging:
        try:
            ring, inner = _unpack(path, Path(staging))
            master = _master_for(ring, settings, username, secret)
        except BackupError as exc:
            return VerifyReport(ok=False, errors=[str(exc)])
        return _verify_inner(inner, master, Path(staging))[0]


def restore(
    path: Path, settings: Settings, username: str | None = None, secret: str | None = None
) -> None:
    """Restore into an empty (or missing) data directory. Never overwrites data."""
    target = settings.data_dir
    if target.exists() and any(target.iterdir()):
        raise BackupError(
            "El directorio de datos de destino no está vacío. Restaura en un directorio "
            "vacío y cambia NEXO_DATA_DIR para usarlo."
        )
    staging_root = target.parent / f".restaurando-{os.urandom(4).hex()}"
    staging_root.mkdir(mode=0o700, parents=True)
    try:
        ring, inner = _unpack(path, staging_root)
        master = _master_for(ring, settings, username, secret)
        report, _ = _verify_inner(inner, master, staging_root)
        if not report.ok:
            raise BackupError("La copia no supera la verificación: " + "; ".join(report.errors[:3]))
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        with archive.decrypted(inner, keyring.backup_key(master), staging_root) as (plain, _h):
            manifest = archive.verify(plain, FORMAT).manifest
            try:
                archive.extract(plain, manifest, target)
            except BaseException:
                for child in target.iterdir():
                    shutil.rmtree(child) if child.is_dir() else child.unlink()
                raise
        fd = os.open(keyring.keyring_path(settings), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(ring, fh, indent=2)
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)
    for sub in (settings.workspaces_dir, settings.tmp_dir):
        sub.mkdir(mode=0o700, exist_ok=True)
    target.chmod(0o700)
    log.info("backup restored workspaces=%s", report.workspaces)
