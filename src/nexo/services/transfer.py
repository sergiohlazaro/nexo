"""Export a workspace to a file and import it as a new workspace (criterion 7.5).

An imported archive is untrusted: besides names and hashes, its database must pass
`PRAGMA integrity_check` and, once migrated, have exactly the schema NEXO creates
(no extra triggers, views or tables), and every original must be named after its hash.
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import sqlcipher3
from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo import __version__
from nexo.crypto import primitives
from nexo.ingestion import storage
from nexo.services import audit
from nexo.services.workspaces import _area
from nexo.storage import archive, migrations
from nexo.storage import db as dbmod
from nexo.storage.db import make_engine
from nexo.storage.global_models import Workspace, WorkspaceMembership
from nexo.storage.stores import WorkspaceStore

FORMAT = "nexo-workspace"
MIN_PASSPHRASE = 10
_HASH = re.compile(r"^[0-9a-f]{64}$")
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


def _check_passphrase(passphrase: str) -> None:
    if len(passphrase or "") < MIN_PASSPHRASE:
        raise TransferError(f"La frase de cifrado debe tener al menos {MIN_PASSPHRASE} caracteres.")


def _header(salt: bytes, params: primitives.KdfParams) -> bytes:
    data = {"f": FORMAT, "s": base64.b64encode(salt).decode(), "k": asdict(params)}
    return json.dumps(data, separators=(",", ":")).encode()


def export_workspace(
    session: Session,
    store: WorkspaceStore,
    ws_uuid: str,
    dest: Path,
    passphrase: str,
    user_id: int | None = None,
) -> Path:
    """Export a workspace as an AES-256-GCM encrypted archive (key from `passphrase`
    with Argon2id). The content inside is plain, so it can be imported elsewhere."""
    _check_passphrase(passphrase)
    ws = _live(session, ws_uuid)
    root = store.root_for(ws_uuid)
    db_key = store.db_key(ws_uuid)
    file_key = store.file_key(ws_uuid)
    tmp_root = store.base.parent / "tmp"
    tmp_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp_root, prefix="export-") as staging:
        snap = dbmod.snapshot(root / "workspace.db", Path(staging) / "copia.db", db_key)
        plain = dbmod.export_with_key(snap, db_key, Path(staging) / "workspace.db", None)
        snap.unlink()
        entries: list[archive.Entry] = [("workspace.db", plain)]
        files = root / "files"
        for original in sorted(files.rglob("*")) if files.is_dir() else []:
            if original.is_file() and not original.is_symlink() and _HASH.fullmatch(original.name):
                entries.append(
                    (
                        original.relative_to(root).as_posix(),
                        archive.Lazy(
                            original.name,
                            partial(storage.materialize, files, original.name, file_key, tmp_root),
                        ),
                    )
                )
        manifest = {
            "format": FORMAT,
            "version": 2,
            "name": ws.name,
            "description": ws.description,
            "area": ws.area.name if ws.area else "",
            "revision": migrations.current_revision(plain),
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "nexo_version": __version__,
        }
        salt, params = os.urandom(16), primitives.DEFAULT_KDF
        key = primitives.derive_key(passphrase, salt, params)
        archive.write(dest, manifest, entries, encrypt=(key, _header(salt, params)))
    audit.record(session, "ws_export", user_id=user_id, workspace_id=ws.id)
    session.commit()
    return dest


def is_encrypted_archive(path: Path) -> bool:
    return primitives.is_encrypted(path)


@contextlib.contextmanager
def _plain_archive(path: Path, passphrase: str | None, tmp_root: Path) -> Iterator[Path]:
    """Yield a plain tar.gz: decrypt an encrypted export with its passphrase."""
    if not primitives.is_encrypted(path):
        yield path  # exports made before encryption (Phase 7)
        return
    if not passphrase:
        raise TransferError("El archivo está cifrado: escribe su frase de cifrado.")
    with path.open("rb") as fh:
        try:
            header = json.loads(primitives.read_header(fh))
            salt = base64.b64decode(header["s"])
            params = primitives.KdfParams(**header["k"])
        except (ValueError, KeyError, TypeError) as exc:
            raise TransferError("El archivo no es una exportación de NEXO válida.") from exc
    if header.get("f") != FORMAT or params.memory_kib > 4 * 1024 * 1024 or params.time_cost > 20:
        raise TransferError("El archivo no es una exportación de NEXO válida.")
    key = primitives.derive_key(passphrase, salt, params)
    try:
        with archive.decrypted(path, key, tmp_root) as (plain, _):
            yield plain
    except primitives.DecryptionError as exc:
        raise TransferError(
            "No se puede abrir el archivo: la frase de cifrado no es correcta o está dañado."
        ) from exc


def _schema(db: Path) -> set[tuple[str, str, str]]:
    con = dbmod.connect(db)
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
    con = dbmod.connect(db)
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        result = con.execute("PRAGMA integrity_check").fetchone()
    except sqlcipher3.DatabaseError as exc:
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
    passphrase: str | None = None,
) -> Workspace:
    tmp_root = store.base.parent / "tmp"
    tmp_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _plain_archive(path, passphrase, tmp_root) as plain:
        return _import_plain(session, store, plain, user_id, name, tmp_root)


def _import_plain(
    session: Session,
    store: WorkspaceStore,
    path: Path,
    user_id: int,
    name: str | None,
    tmp_root: Path,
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

    new_uuid = str(uuid.uuid4())
    db_key = store.db_key(new_uuid)  # None when encryption is off; raises if locked
    file_key = store.file_key(new_uuid)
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
        if db_key is not None:  # encrypt the imported data with this installation's keys
            encrypted = dbmod.export_with_key(db, None, content / "cifrada.db", db_key)
            db.unlink()
            encrypted.rename(db)
            for original in sorted((content / "files").rglob("*")):
                if original.is_file():
                    storage.encrypt_into(original, original, file_key, original.name)
        db.chmod(0o600)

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
