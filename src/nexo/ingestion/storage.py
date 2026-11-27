"""Content-addressed storage of originals: `files/<aa>/<sha256>`, mode 0600.

The user-supplied filename is metadata only and never becomes part of a path.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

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


def store(spooled: SpooledUpload, files_dir: Path) -> Path:
    target = original_path(files_dir, spooled.sha256)
    target.parent.mkdir(mode=0o700, exist_ok=True)
    shutil.move(spooled.path, target)
    target.chmod(0o600)
    return target


def remove(files_dir: Path, sha256: str) -> None:
    path = original_path(files_dir, sha256)
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # directory not empty
        path.parent.rmdir()
