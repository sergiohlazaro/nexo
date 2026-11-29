"""Export a workspace to a file and import it as a new workspace (criterion 7.5).

An imported archive is untrusted: besides names and hashes, its database must pass
`PRAGMA integrity_check` and, once migrated, have exactly the schema NEXO creates
(no extra triggers, views or tables), and every original must be named after its hash.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo import __version__
from nexo.services import audit
from nexo.services.workspaces import _area
from nexo.storage import archive, migrations
from nexo.storage.db import make_engine
from nexo.storage.global_models import Workspace, WorkspaceMembership
from nexo.storage.stores import WorkspaceStore

FORMAT = "nexo-workspace"
SUFFIX = ".nexo"
_ORIGINAL = re.compile(r"^files/([0-9a-f]{2})/([0-9a-f]{64})$")
_VEC_TRIGGER = (
    "CREATE TRIGGER chunk_vec_ad AFTER DELETE ON chunk BEGIN "
    "DELETE FROM chunk_vec WHERE rowid = old.id; END"
)


class TransferError(ValueError):
    """Safe to show."""


def _live(session: Session, ws_uuid: str) -> Workspace:
    ws = session.scalar(
        select(Workspace).where(Workspace.uuid == ws_uuid, Workspace.status != "deleted")
    )
    if ws is None:
        raise TransferError("El espacio no existe.")
    return ws


def export_workspace(
    session: Session, store: WorkspaceStore, ws_uuid: str, dest: Path, user_id: int | None = None
) -> Path:
    ws = _live(session, ws_uuid)
    root = store.root_for(ws_uuid)
    tmp_root = store.base.parent / "tmp"
    tmp_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp_root, prefix="export-") as staging:
        snap = archive.snapshot(root / "workspace.db", Path(staging) / "workspace.db")
        entries = [("workspace.db", snap)]
        files = root / "files"
        for original in sorted(files.rglob("*")) if files.is_dir() else []:
            if original.is_file() and not original.is_symlink():
                entries.append((original.relative_to(root).as_posix(), original))
        manifest = {
            "format": FORMAT,
            "version": 1,
            "name": ws.name,
            "description": ws.description,
            "area": ws.area.name if ws.area else "",
            "revision": migrations.current_revision(snap),
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "nexo_version": __version__,
        }
        archive.write(dest, manifest, entries)
    audit.record(session, "ws_export", user_id=user_id, workspace_id=ws.id)
    session.commit()
    return dest


def _schema(db: Path) -> set[tuple[str, str, str]]:
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT type, name, coalesce(sql, '') FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
    finally:
        con.close()
    return {(t, n, " ".join(s.split())) for t, n, s in rows}


def _vec_object(kind: str, name: str, sql: str) -> bool:
    """Objects sqlite-vec creates on first use (absent from a fresh reference database)."""
    if kind == "table" and name == "chunk_vec":
        return sql.startswith("CREATE VIRTUAL TABLE chunk_vec USING vec0(")
    if kind == "trigger" and name == "chunk_vec_ad":
        return sql == " ".join(_VEC_TRIGGER.split())
    if name.startswith("chunk_vec_") and kind == "table":
        return sql.split("(")[0].strip() in (f"CREATE TABLE {name}", f'CREATE TABLE "{name}"')
    return name.startswith("chunk_vec_") and kind == "index"


def _check_database(db: Path, reference: Path) -> None:
    con = sqlite3.connect(db)
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        result = con.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as exc:
        raise TransferError("La base de datos del archivo no es válida.") from exc
    finally:
        con.close()
    if not result or result[0] != "ok":
        raise TransferError("La base de datos del archivo está dañada.")
    found = _schema(db)
    expected = _schema(reference)
    extra = {name for kind, name, sql in found - expected if not _vec_object(kind, name, sql)}
    if extra or expected - found:
        raise TransferError(
            "La estructura de la base de datos del archivo no coincide con la de NEXO."
        )


def import_workspace(
    session: Session,
    store: WorkspaceStore,
    path: Path,
    user_id: int,
    name: str | None = None,
) -> Workspace:
    report = archive.verify(path, FORMAT)
    if not report.ok:
        raise TransferError("El archivo no supera la verificación: " + "; ".join(report.errors[:3]))
    manifest = report.manifest
    listed: dict[str, str] = manifest["files"]
    if "workspace.db" not in listed:
        raise TransferError("El archivo no contiene la base de datos del espacio.")
    for member, digest in listed.items():
        if member == "workspace.db":
            continue
        match = _ORIGINAL.fullmatch(member)
        if not match or match.group(2) != digest or not match.group(2).startswith(match.group(1)):
            raise TransferError("El archivo contiene ficheros no esperados.")
    revision = manifest.get("revision")
    if revision not in migrations.known_revisions("workspace"):
        raise TransferError("El archivo procede de una versión de NEXO más reciente o desconocida.")

    tmp_root = store.base.parent / "tmp"
    tmp_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=tmp_root, prefix="import-"))
    try:
        content = staging / "espacio"
        content.mkdir(mode=0o700)
        archive.extract(path, manifest, content)
        (content / "files").mkdir(mode=0o700, exist_ok=True)
        db = content / "workspace.db"
        engine = make_engine(db, load_vec=True)
        try:
            migrations.upgrade(engine, "workspace")
        finally:
            engine.dispose()
        reference = staging / "referencia.db"
        ref_engine = make_engine(reference, load_vec=True)
        try:
            migrations.upgrade(ref_engine, "workspace")
        finally:
            ref_engine.dispose()
        _check_database(db, reference)
        for leftover in content.glob("workspace.db-*"):
            leftover.unlink()
        db.chmod(0o600)

        new_uuid = str(uuid.uuid4())
        title = (name or f"{str(manifest.get('name') or 'Espacio')[:100]} (importado)").strip()
        ws = Workspace(
            uuid=new_uuid,
            name=title[:120],
            description=str(manifest.get("description") or "")[:2000],
        )
        ws.area = _area(session, str(manifest.get("area") or ""))
        session.add(ws)
        session.flush()
        session.add(WorkspaceMembership(user_id=user_id, workspace_id=ws.id, role="owner"))
        content.rename(store.root_for(new_uuid))
        audit.record(session, "ws_import", user_id=user_id, workspace_id=ws.id)
        return ws
    except archive.ArchiveError as exc:
        raise TransferError(str(exc)) from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
