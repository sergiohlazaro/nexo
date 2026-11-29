"""Key derivation and authenticated streaming encryption.

Stream format (`NEXOENC1`): an 8-byte magic, a 1-byte header length N, N bytes of header
(caller-defined, authenticated), then chunks of `len(4, big-endian) || AES-GCM(chunk)`.
Each chunk's nonce is `prefix(7) || counter(4) || last(1)`, so reordering, truncation or
appending is detected. Default chunk: 1 MiB.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from typing import BinaryIO

from argon2.low_level import Type, hash_secret_raw
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"NEXOENC1"
CHUNK = 1024 * 1024
KEY_BYTES = 32


class DecryptionError(ValueError):
    """Wrong key, or the data was modified or truncated. Safe to show."""


@dataclass(frozen=True)
class KdfParams:
    time_cost: int = 3
    memory_kib: int = 256 * 1024  # 256 MiB: slows down guessing short passwords
    parallelism: int = 2


DEFAULT_KDF = KdfParams()


def derive_key(secret: str, salt: bytes, params: KdfParams = DEFAULT_KDF) -> bytes:
    return hash_secret_raw(
        secret.encode("utf-8"),
        salt,
        time_cost=params.time_cost,
        memory_cost=params.memory_kib,
        parallelism=params.parallelism,
        hash_len=KEY_BYTES,
        type=Type.ID,
    )


def subkey(master: bytes, purpose: str) -> bytes:
    """Independent key for one purpose (a workspace database, its files, backups…)."""
    return HKDF(
        algorithm=hashes.SHA256(), length=KEY_BYTES, salt=None, info=purpose.encode()
    ).derive(master)


def key_id(master: bytes) -> str:
    """Public fingerprint to check that an unlocked key is the right one."""
    return hashlib.sha256(subkey(master, "nexo/key-id")).hexdigest()[:16]


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def seal(key: bytes, data: bytes, context: bytes) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    return nonce, AESGCM(key).encrypt(nonce, data, context)


def unseal(key: bytes, nonce: bytes, data: bytes, context: bytes) -> bytes:
    try:
        return AESGCM(key).decrypt(nonce, data, context)
    except InvalidTag as exc:
        raise DecryptionError("Clave incorrecta o datos alterados.") from exc


# --- Streams ----------------------------------------------------------------------------


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    return prefix + struct.pack(">I", counter) + (b"\x01" if last else b"\x00")


class EncryptingWriter:
    """File-like writer: plaintext in, NEXOENC1 stream out. Call close() to finish."""

    def __init__(self, out: BinaryIO, key: bytes, header: bytes = b"", chunk: int = CHUNK):
        if len(header) > 255:
            raise ValueError("cabecera demasiado larga")
        self.out, self.aead, self.chunk = out, AESGCM(key), chunk
        self.prefix = os.urandom(7)
        self.aad = MAGIC + bytes([len(header)]) + header
        self.counter, self.buffer, self.closed = 0, bytearray(), False
        out.write(self.aad + self.prefix)

    def write(self, data: bytes) -> int:
        self.buffer += data
        while len(self.buffer) > self.chunk:
            self._emit(bytes(self.buffer[: self.chunk]), last=False)
            del self.buffer[: self.chunk]
        return len(data)

    def _emit(self, block: bytes, last: bool) -> None:
        sealed = self.aead.encrypt(_nonce(self.prefix, self.counter, last), block, self.aad)
        self.out.write(struct.pack(">I", len(sealed)) + sealed)
        self.counter += 1

    def flush(self) -> None:
        pass

    def close(self) -> None:
        if not self.closed:
            self._emit(bytes(self.buffer), last=True)
            self.buffer.clear()
            self.closed = True

    def __enter__(self) -> EncryptingWriter:
        return self

    def __exit__(self, *exc: object) -> None:
        if exc[0] is None:
            self.close()


def read_header(src: BinaryIO) -> bytes:
    head = src.read(len(MAGIC) + 1)
    if len(head) < len(MAGIC) + 1 or head[: len(MAGIC)] != MAGIC:
        raise DecryptionError("El fichero no está cifrado con el formato de NEXO.")
    header = src.read(head[-1])
    if len(header) != head[-1]:
        raise DecryptionError("El fichero cifrado está incompleto.")
    return header


def decrypt_chunks(src: BinaryIO, key: bytes, header: bytes, chunk: int = CHUNK) -> Iterator[bytes]:
    """Yield plaintext blocks; `read_header` must have been called on `src` first."""
    aad = MAGIC + bytes([len(header)]) + header
    aead = AESGCM(key)
    prefix = src.read(7)
    if len(prefix) != 7:
        raise DecryptionError("El fichero cifrado está incompleto.")
    counter = 0
    while True:
        raw = src.read(4)
        if len(raw) != 4:
            raise DecryptionError("El fichero cifrado está incompleto o alterado.")
        (length,) = struct.unpack(">I", raw)
        if length > chunk + 16:
            raise DecryptionError("El fichero cifrado está alterado.")
        sealed = src.read(length)
        if len(sealed) != length:
            raise DecryptionError("El fichero cifrado está incompleto o alterado.")
        last = src.peek(1)[:1] == b"" if hasattr(src, "peek") else _at_end(src)
        try:
            block = aead.decrypt(_nonce(prefix, counter, last), sealed, aad)
        except InvalidTag as exc:
            raise DecryptionError("Clave incorrecta o fichero alterado.") from exc
        yield block
        counter += 1
        if last:
            return


def _at_end(src: BinaryIO) -> bool:
    pos = src.tell()
    end = src.read(1) == b""
    src.seek(pos)
    return end


def is_encrypted(path: os.PathLike[str] | str) -> bool:
    with open(path, "rb") as fh:
        return fh.read(len(MAGIC)) == MAGIC


def encrypt_file(src: BinaryIO, dst: BinaryIO, key: bytes, header: bytes = b"") -> None:
    with EncryptingWriter(dst, key, header) as writer:
        while block := src.read(CHUNK):
            writer.write(block)


def decrypt_file(src: BinaryIO, dst: BinaryIO, key: bytes) -> bytes:
    """Decrypt a whole stream; returns its header. Raises DecryptionError."""
    header = read_header(src)
    for block in decrypt_chunks(src, key, header):
        dst.write(block)
    return header
