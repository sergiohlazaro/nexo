"""Verified archives (tar.gz + manifest.json with the SHA-256 of every file).

Used by full backups and workspace exports. Reading never uses `extractall`: every member
must be a regular file with a safe relative name listed in the manifest, and its hash is
checked both when verifying and while extracting.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import tarfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from nexo.crypto import primitives

_CHUNK = 1024 * 1024
MAX_MANIFEST = 16 * 1024 * 1024
_SAFE_PART = re.compile(r"^[A-Za-z0-9._-]+$")


class ArchiveError(ValueError):
    """Invalid or unsafe archive. Safe to show."""


@dataclass
class Report:
    ok: bool
    manifest: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(_CHUNK):
            digest.update(block)
    return digest.hexdigest()


def safe_name(name: str) -> bool:
    if not name or name.startswith("/") or "\\" in name:
        return False
    parts = PurePosixPath(name).parts
    return all(p not in (".", "..") and _SAFE_PART.fullmatch(p) for p in parts)


@dataclass(frozen=True)
class Lazy:
    """An entry produced on demand (e.g. an original decrypted only while it is added)."""

    sha256: str
    materialize: Callable[[], AbstractContextManager[Path]]


Entry = tuple[str, Path | Lazy]


def write(
    dest: Path,
    manifest: dict[str, Any],
    entries: list[Entry],
    encrypt: tuple[bytes, bytes] | None = None,
) -> Path:
    """Write the archive atomically with mode 0600. With `encrypt=(key, header)` the
    tar.gz is written straight into an AES-GCM stream (no plaintext archive on disk)."""
    hashes = {
        name: src.sha256 if isinstance(src, Lazy) else sha256_file(src) for name, src in entries
    }
    manifest = {**manifest, "files": hashes}
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = dest.with_name(f".{dest.name}.parcial")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as raw:
            sink = primitives.EncryptingWriter(raw, *encrypt) if encrypt else raw
            with tarfile.open(fileobj=sink, mode="w|gz" if encrypt else "w:gz") as tar:
                data = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
                info = tarfile.TarInfo("manifest.json")
                info.size, info.mode = len(data), 0o600
                tar.addfile(info, io.BytesIO(data))
                for name, src in entries:
                    with (
                        src.materialize()
                        if isinstance(src, Lazy)
                        else contextlib.nullcontext(src) as path
                    ):
                        info = tarfile.TarInfo(name)
                        info.size, info.mode = path.stat().st_size, 0o600
                        with path.open("rb") as fh:
                            tar.addfile(info, fh)
            if encrypt:
                sink.close()
        tmp.replace(dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dest


@contextlib.contextmanager
def decrypted(path: Path, key: bytes, tmp_dir: Path) -> Iterator[tuple[Path, bytes]]:
    """Decrypt an encrypted archive to a private temporary file; yields (path, header)."""
    tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    plain = tmp_dir / f"archivo-{os.urandom(8).hex()}.tar.gz"
    fd = os.open(plain, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with path.open("rb") as src, os.fdopen(fd, "wb") as out:
            header = primitives.decrypt_file(src, out, key)
        yield plain, header
    finally:
        plain.unlink(missing_ok=True)


def _open(path: Path) -> tarfile.TarFile:
    try:
        return tarfile.open(path, mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise ArchiveError("El archivo no es una copia de NEXO válida.") from exc


def verify(path: Path, expected_format: str) -> Report:
    """Check structure, names and hashes without extracting anything."""
    report = Report(ok=False)
    try:
        tar = _open(path)
    except ArchiveError as exc:
        report.errors.append(str(exc))
        return report
    seen: dict[str, str] = {}
    try:
        with tar:
            for member in tar:
                if not member.isreg():
                    report.errors.append(
                        f"Elemento no permitido (no es un fichero): {member.name[:80]}"
                    )
                    continue
                if not safe_name(member.name):
                    report.errors.append(f"Nombre de ruta no permitido: {member.name[:80]}")
                    continue
                if member.name in seen:
                    report.errors.append(f"Fichero repetido: {member.name[:80]}")
                    continue
                fh = tar.extractfile(member)
                if member.name == "manifest.json":
                    if member.size > MAX_MANIFEST:
                        report.errors.append("El manifiesto es demasiado grande.")
                        continue
                    try:
                        report.manifest = json.loads(fh.read())
                    except ValueError:
                        report.errors.append("El manifiesto no es JSON válido.")
                    seen[member.name] = ""
                    continue
                digest = hashlib.sha256()
                while block := fh.read(_CHUNK):
                    digest.update(block)
                seen[member.name] = digest.hexdigest()
    except (tarfile.TarError, OSError, EOFError):
        report.errors.append("El archivo está dañado o incompleto.")
        return report
    manifest = report.manifest
    if not isinstance(manifest, dict) or manifest.get("format") != expected_format:
        report.errors.append("El archivo no es del tipo esperado o le falta el manifiesto.")
        return report
    listed = manifest.get("files")
    if not isinstance(listed, dict):
        report.errors.append("El manifiesto no enumera los ficheros.")
        return report
    for name, digest in listed.items():
        if name not in seen:
            report.errors.append(f"Falta un fichero: {str(name)[:80]}")
        elif seen[name] != digest:
            report.errors.append(f"El contenido no coincide con el manifiesto: {str(name)[:80]}")
    for name in seen:
        if name != "manifest.json" and name not in listed:
            report.errors.append(f"Fichero no declarado en el manifiesto: {name[:80]}")
    report.ok = not report.errors
    return report


def extract(path: Path, manifest: dict[str, Any], dest: Path) -> None:
    """Extract a verified archive into `dest` (0700 directories, 0600 files), checking each
    hash again while writing. On any problem nothing partial is left behind by callers
    that extract into a staging directory."""
    listed: dict[str, str] = manifest["files"]
    root = dest.resolve()
    with _open(path) as tar:
        for member in tar:
            if member.name == "manifest.json":
                continue
            if not member.isreg() or member.name not in listed or not safe_name(member.name):
                raise ArchiveError("El archivo ha cambiado durante la restauración.")
            target = (root / member.name).resolve()
            if root not in target.parents:
                raise ArchiveError("Nombre de ruta no permitido en el archivo.")
            for parent in reversed(target.parents):
                if parent == root or root in parent.parents:
                    with contextlib.suppress(FileExistsError):
                        parent.mkdir(mode=0o700)
            digest = hashlib.sha256()
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out:
                fh = tar.extractfile(member)
                while block := fh.read(_CHUNK):
                    digest.update(block)
                    out.write(block)
            if digest.hexdigest() != listed[member.name]:
                raise ArchiveError("El archivo ha cambiado durante la restauración.")
