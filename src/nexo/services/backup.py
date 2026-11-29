"""Full backups of NEXO_DATA_DIR (criterion 7.4).

A backup holds a consistent snapshot of the global database and of every workspace
database (SQLite online backup API, so NEXO can keep running) plus the originals.
Archives are private (0600, in a 0700 folder), verified by hash and rotated.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from nexo import __version__
from nexo.config import Settings
from nexo.storage import archive, migrations
from nexo.storage.stores import UUID_RE

log = logging.getLogger("nexo.backup")
FORMAT = "nexo-backup"
PREFIX = "nexo-backup-"
DEFAULT_KEEP = 7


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
    return sorted(folder.glob(f"{PREFIX}*.tar.gz"), reverse=True)


def _workspace_dirs(settings: Settings) -> list[Path]:
    base = settings.workspaces_dir
    if not base.is_dir():
        return []
    return sorted(
        d for d in base.iterdir() if UUID_RE.fullmatch(d.name) and (d / "workspace.db").is_file()
    )


def create(settings: Settings, keep: int = DEFAULT_KEEP, dest_dir: Path | None = None) -> Path:
    if not settings.global_db_path.is_file():
        raise BackupError("No hay datos que copiar: la base global no existe.")
    folder = dest_dir or backups_dir(settings)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    settings.tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    with tempfile.TemporaryDirectory(dir=settings.tmp_dir, prefix="backup-") as staging:
        stage = Path(staging)
        entries = [("nexo.db", archive.snapshot(settings.global_db_path, stage / "nexo.db"))]
        workspaces = []
        for ws_dir in _workspace_dirs(settings):
            snap = archive.snapshot(ws_dir / "workspace.db", stage / f"{ws_dir.name}.db")
            entries.append((f"workspaces/{ws_dir.name}/workspace.db", snap))
            files = ws_dir / "files"
            for original in sorted(files.rglob("*")) if files.is_dir() else []:
                if original.is_file() and not original.is_symlink():
                    rel = original.relative_to(ws_dir).as_posix()
                    entries.append((f"workspaces/{ws_dir.name}/{rel}", original))
            workspaces.append({"uuid": ws_dir.name, "revision": migrations.current_revision(snap)})
        manifest = {
            "format": FORMAT,
            "version": 1,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "nexo_version": __version__,
            "global_revision": migrations.current_revision(entries[0][1]),
            "workspaces": workspaces,
        }
        path = archive.write(folder / f"{PREFIX}{stamp}.tar.gz", manifest, entries)
    log.info("backup created workspaces=%s files=%s", len(workspaces), len(entries))
    if dest_dir is None:
        for old in list_backups(settings)[max(keep, 1) :]:
            old.unlink(missing_ok=True)
    return path


def verify(path: Path) -> VerifyReport:
    report = archive.verify(path, FORMAT)
    manifest = report.manifest if isinstance(report.manifest, dict) else {}
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    errors = list(report.errors)
    if report.ok and "nexo.db" not in files:
        errors.append("La copia no contiene la base global.")
    return VerifyReport(
        ok=not errors,
        errors=errors,
        workspaces=len(manifest.get("workspaces") or []),
        files=sum(1 for n in files if "/files/" in n),
        created_at=str(manifest.get("created_at", "")),
    )


def restore(path: Path, settings: Settings) -> None:
    """Restore into an empty (or missing) data directory. Never overwrites data."""
    target = settings.data_dir
    if target.exists() and any(target.iterdir()):
        raise BackupError(
            "El directorio de datos de destino no está vacío. Restaura en un directorio "
            "vacío y cambia NEXO_DATA_DIR para usarlo."
        )
    report = verify(path)
    if not report.ok:
        raise BackupError("La copia no supera la verificación: " + "; ".join(report.errors[:3]))
    manifest = archive.verify(path, FORMAT).manifest
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        archive.extract(path, manifest, target)
    except BaseException:
        for child in target.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        raise
    for sub in (settings.workspaces_dir, settings.tmp_dir):
        sub.mkdir(mode=0o700, exist_ok=True)
    target.chmod(0o700)
    log.info("backup restored workspaces=%s", report.workspaces)
