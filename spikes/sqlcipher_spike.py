"""Spike for ADR 0016: can NEXO's workspace databases use SQLCipher?

Not part of the application. Run in a separate environment:

    uv venv /tmp/sqlcipher-venv && VIRTUAL_ENV=/tmp/sqlcipher-venv \\
        uv pip install sqlcipher3 sqlite-vec==0.1.9 sqlalchemy
    /tmp/sqlcipher-venv/bin/python spikes/sqlcipher_spike.py

Checks: encryption at rest, FTS5 with NEXO's tokenizer, sqlite-vec loading and KNN,
online backup API, SQLAlchemy, wrong key behaviour, and cost against plain SQLite.
Synthetic data only.
"""

from __future__ import annotations

import random
import sqlite3
import struct
import tempfile
import time
from pathlib import Path

import sqlcipher3
import sqlite_vec

KEY = "x'" + "2b" * 32 + "'"  # raw 256-bit key, as a key-derivation step would produce
WORDS = "acceso aprobación responsable seguridad procedimiento excepción riesgo política".split()
N_CHUNKS, DIM = 5000, 256


def setup(con, encrypted: bool) -> None:
    if encrypted:
        con.execute(f'PRAGMA key = "{KEY}"')
    con.execute("PRAGMA journal_mode=WAL")
    con.enable_load_extension(True)
    sqlite_vec.load(con)
    con.enable_load_extension(False)


def fill(con) -> float:
    rng = random.Random(1)  # noqa: S311
    start = time.perf_counter()
    con.execute("CREATE TABLE chunk(id INTEGER PRIMARY KEY, text TEXT)")
    con.execute(
        "CREATE VIRTUAL TABLE chunk_fts USING fts5(text, content='chunk', content_rowid='id', "
        "tokenize='unicode61 remove_diacritics 2')"
    )
    con.execute(f"CREATE VIRTUAL TABLE chunk_vec USING vec0(embedding float[{DIM}] distance_metric=cosine)")
    for i in range(1, N_CHUNKS + 1):
        text = " ".join(rng.choice(WORDS) for _ in range(120))
        con.execute("INSERT INTO chunk(id, text) VALUES (?, ?)", (i, text))
        con.execute("INSERT INTO chunk_fts(rowid, text) VALUES (?, ?)", (i, text))
        vec = [rng.random() for _ in range(DIM)]
        con.execute("INSERT INTO chunk_vec(rowid, embedding) VALUES (?, ?)", (i, struct.pack(f"{DIM}f", *vec)))
    con.commit()
    return time.perf_counter() - start


def queries(con) -> tuple[float, float]:
    probe = struct.pack(f"{DIM}f", *([0.5] * DIM))
    start = time.perf_counter()
    for _ in range(50):
        assert con.execute("SELECT rowid FROM chunk_fts WHERE chunk_fts MATCH 'aprobacion' LIMIT 20").fetchall()
    fts = (time.perf_counter() - start) / 50 * 1000
    start = time.perf_counter()
    for _ in range(50):
        rows = con.execute(
            "SELECT rowid, distance FROM chunk_vec WHERE embedding MATCH ? AND k = 10", (probe,)
        ).fetchall()
        assert len(rows) == 10
    knn = (time.perf_counter() - start) / 50 * 1000
    return fts, knn


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        results = {}
        for label, module, encrypted in (("sqlite", sqlite3, False), ("sqlcipher", sqlcipher3, True)):
            path = root / f"{label}.db"
            con = module.connect(path)
            setup(con, encrypted)
            build = fill(con)
            fts, knn = queries(con)
            con.close()
            results[label] = (build, fts, knn, path.stat().st_size)
            print(f"{label:9s} carga {build:5.2f} s · FTS {fts:5.2f} ms · KNN {knn:5.2f} ms · {path.stat().st_size / 1e6:.1f} MB")

        enc = root / "sqlcipher.db"
        raw = enc.read_bytes()
        print("cabecera en claro:", raw[:16] == b"SQLite format 3\x00", "· texto visible:", b"aprobaci" in raw)

        try:
            bad = sqlcipher3.connect(enc)
            bad.execute("PRAGMA key = 'clave-erronea'")
            bad.execute("SELECT count(*) FROM chunk").fetchone()
            print("clave errónea: ¡abre!")
        except sqlcipher3.DatabaseError as exc:
            print("clave errónea: rechazada ->", exc)

        src = sqlcipher3.connect(enc)
        setup(src, True)
        dst = sqlcipher3.connect(root / "copia.db")
        dst.execute(f'PRAGMA key = "{KEY}"')
        src.backup(dst)
        n = dst.execute("SELECT count(*) FROM chunk").fetchone()[0]
        print("API de copia en línea (cifrada -> cifrada):", n == N_CHUNKS)

        plain = sqlite3.connect(enc)
        try:
            plain.execute("SELECT count(*) FROM chunk").fetchone()
            print("sqlite3 estándar abre la base cifrada: sí")
        except sqlite3.DatabaseError:
            print("sqlite3 estándar abre la base cifrada: no (las herramientas actuales dejan de servir)")

        from sqlalchemy import create_engine, event, text

        engine = create_engine(f"sqlite:///{enc}", module=sqlcipher3)

        @event.listens_for(engine, "connect")
        def _key(dbapi_con, _):  # type: ignore[no-untyped-def]
            setup(dbapi_con, True)

        with engine.connect() as c:
            print("SQLAlchemy:", c.execute(text("SELECT count(*) FROM chunk_vec")).scalar() == N_CHUNKS)
        b, f, k, _ = results["sqlite"]
        b2, f2, k2, _ = results["sqlcipher"]
        print(f"sobrecoste: carga x{b2 / b:.2f} · FTS x{f2 / f:.2f} · KNN x{k2 / k:.2f}")


if __name__ == "__main__":
    main()
