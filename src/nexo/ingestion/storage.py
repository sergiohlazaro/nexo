"""Content-addressed storage of originals: `files/<aa>/<sha256>`, mode 0600.

The user-supplied filename is metadata only and never becomes part of a path. With
encryption enabled (ADR 0017) the file holds an AES-256-GCM stream bound to its hash;
`materialize` decrypts it to a private temporary file only while it is being read.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from nexo.crypto import primitives

_CHUNK = 1024 * 1024


class TooLargeError(Exception):
    pass


@dataclass(frozen=True)
class SpooledUpload:
    path: Path
    sha256: str
    size: int


def spool(stream: BinaryIO, tmp_dir: Path, max_bytes: int) -> SpooledUpload:
    """Copy an upload to a private temp file, hashing it and enforcing the size limit."""
    path = tmp_dir / f"upload-{secrets.token_hex(16)}"
    digest = hashlib.sha256()
    size = 0
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            while block := stream.read(_CHUNK):
                size += len(block)
                if size > max_bytes:
                    raise TooLargeError
                digest.update(block)
                out.write(block)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return SpooledUpload(path=path, sha256=digest.hexdigest(), size=size)


def original_path(files_dir: Path, sha256: str) -> Path:
    if len(sha256) != 64 or not all(c in "0123456789abcdef" for c in sha256):
        raise ValueError("hash no válido")
    return files_dir / sha256[:2] / sha256


def _header(sha256: str) -> bytes:
    return f"original/{sha256}".encode()


def store(spooled: SpooledUpload, files_dir: Path, key: bytes | None = None) -> Path:
    target = original_path(files_dir, spooled.sha256)
    target.parent.mkdir(mode=0o700, exist_ok=True)
    if key is None:
        shutil.move(spooled.path, target)
    else:
        encrypt_into(spooled.path, target, key, spooled.sha256)
    target.chmod(0o600)
    return target


def encrypt_into(source: Path, target: Path, key: bytes, sha256: str) -> None:
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with source.open("rb") as src, os.fdopen(fd, "wb") as out:
            primitives.encrypt_file(src, out, key, _header(sha256))
        tmp.replace(target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def materialize(
    files_dir: Path, sha256: str, key: bytes | None, tmp_dir: Path | None
) -> Iterator[Path]:
    """Yield a readable plaintext path of an original (decrypted to a private temporary
    file if it is encrypted; removed afterwards)."""
    path = original_path(files_dir, sha256)
    if not primitives.is_encrypted(path):
        yield path
        return
    if key is None:
        raise primitives.DecryptionError("El original está cifrado y NEXO está bloqueado.")
    folder = tmp_dir or path.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    plain = folder / f"original-{secrets.token_hex(16)}"
    fd = os.open(plain, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with path.open("rb") as src, os.fdopen(fd, "wb") as out:
            header = primitives.decrypt_file(src, out, key)
        if header != _header(sha256):
            raise primitives.DecryptionError("El original no corresponde a su registro.")
        yield plain
    finally:
        plain.unlink(missing_ok=True)


def remove(files_dir: Path, sha256: str) -> None:
    path = original_path(files_dir, sha256)
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # directory not empty
        path.parent.rmdir()
