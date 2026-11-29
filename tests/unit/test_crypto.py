"""Streaming encryption and key derivation (ADR 0017)."""

import io

import pytest

from nexo.crypto import primitives as p

KEY = bytes(range(32))


def roundtrip(data: bytes, chunk: int = 8) -> bytes:
    out = io.BytesIO()
    with p.EncryptingWriter(out, KEY, b"cabecera", chunk=chunk) as w:
        w.write(data)
    src = io.BytesIO(out.getvalue())
    header = p.read_header(src)
    assert header == b"cabecera"
    return b"".join(p.decrypt_chunks(src, KEY, header, chunk=chunk)), out.getvalue()


@pytest.mark.parametrize("size", [0, 1, 8, 9, 100])
def test_roundtrip_any_size(size):
    data = bytes(i % 251 for i in range(size))
    plain, sealed = roundtrip(data)
    assert plain == data
    assert data[:8] not in sealed[20:] or size < 8


def _decrypt(blob: bytes, key=KEY) -> bytes:
    src = io.BytesIO(blob)
    header = p.read_header(src)
    return b"".join(p.decrypt_chunks(src, key, header, chunk=8))


def test_wrong_key_tampering_truncation_and_extension_are_detected():
    _, sealed = roundtrip(b"documento confidencial de prueba")
    with pytest.raises(p.DecryptionError):
        _decrypt(sealed, key=bytes(32))
    flipped = bytearray(sealed)
    flipped[-5] ^= 1
    with pytest.raises(p.DecryptionError):
        _decrypt(bytes(flipped))
    last_chunk = 4 + 16 + 0  # the final (possibly empty) chunk
    with pytest.raises(p.DecryptionError):
        _decrypt(sealed[: -(last_chunk + 8)])
    with pytest.raises(p.DecryptionError):
        _decrypt(sealed + sealed[-30:])
    header_changed = sealed.replace(b"cabecera", b"cabecerA", 1)
    with pytest.raises(p.DecryptionError):
        _decrypt(header_changed)


def test_plain_files_are_not_mistaken_for_encrypted(tmp_path):
    f = tmp_path / "a"
    f.write_bytes(b"%PDF-1.7")
    assert not p.is_encrypted(f)
    with pytest.raises(p.DecryptionError, match="formato"):
        p.read_header(io.BytesIO(b"%PDF-1.7 hola"))


def test_kdf_and_subkeys_are_deterministic_and_separated():
    params = p.KdfParams(time_cost=1, memory_kib=1024, parallelism=1)
    k1 = p.derive_key("contraseña", b"s" * 16, params)
    assert k1 == p.derive_key("contraseña", b"s" * 16, params)
    assert k1 != p.derive_key("contraseña", b"t" * 16, params)
    assert p.subkey(KEY, "a") != p.subkey(KEY, "b")
    assert len(p.key_id(KEY)) == 16
