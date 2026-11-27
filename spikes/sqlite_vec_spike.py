"""Spike (Fase 3, ADR 0004): sqlite-vec with 10 000 x 1024 vectors.

Checks: extension loading, KNN latency with cosine distance, and that deleting a chunk
removes its vector through a trigger in the same transaction. Synthetic random data.
Run: uv run python spikes/sqlite_vec_spike.py
"""

import random
import sqlite3
import statistics
import struct
import tempfile
import time
from pathlib import Path

import sqlite_vec

N, DIM, K = 10_000, 1024, 30


def vec(values: list[float]) -> bytes:
    return struct.pack(f"{len(values)}f", *values)


def random_unit(rng: random.Random) -> list[float]:
    v = [rng.gauss(0, 1) for _ in range(DIM)]
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v]


def main() -> None:
    rng = random.Random(7)
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "spike.db"
        conn = sqlite3.connect(db)
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("CREATE TABLE chunk (id INTEGER PRIMARY KEY, text TEXT)")
        conn.execute(
            f"CREATE VIRTUAL TABLE chunk_vec USING vec0(embedding float[{DIM}] distance_metric=cosine)"
        )
        conn.execute(
            "CREATE TRIGGER chunk_vec_ad AFTER DELETE ON chunk BEGIN "
            "DELETE FROM chunk_vec WHERE rowid = old.id; END"
        )

        t0 = time.perf_counter()
        with conn:
            for i in range(1, N + 1):
                conn.execute("INSERT INTO chunk(id, text) VALUES (?, ?)", (i, f"t{i}"))
                conn.execute(
                    "INSERT INTO chunk_vec(rowid, embedding) VALUES (?, ?)",
                    (i, vec(random_unit(rng))),
                )
        insert_s = time.perf_counter() - t0

        timings = []
        for _ in range(30):
            q = vec(random_unit(rng))
            t0 = time.perf_counter()
            rows = conn.execute(
                "SELECT rowid, distance FROM chunk_vec WHERE embedding MATCH ? AND k = ? "
                "ORDER BY distance",
                (q, K),
            ).fetchall()
            timings.append((time.perf_counter() - t0) * 1000)
            assert len(rows) == K
        timings.sort()

        # Exact match must come first with distance ~0.
        probe = conn.execute("SELECT embedding FROM chunk_vec WHERE rowid = 1234").fetchone()[0]
        top = conn.execute(
            "SELECT rowid, distance FROM chunk_vec WHERE embedding MATCH ? AND k = 1",
            (probe,),
        ).fetchone()

        with conn:
            conn.execute("DELETE FROM chunk WHERE id BETWEEN 1 AND 100")
        left = conn.execute("SELECT count(*) FROM chunk_vec").fetchone()[0]
        size_mb = db.stat().st_size / 1_048_576
        conn.close()

    print(f"sqlite-vec {sqlite_vec.__version__ if hasattr(sqlite_vec, '__version__') else ''}")
    print(f"insert {N} x {DIM}: {insert_s:.1f} s · DB {size_mb:.0f} MB")
    print(
        f"KNN k={K}: mediana {statistics.median(timings):.1f} ms · p95 "
        f"{timings[int(len(timings) * 0.95) - 1]:.1f} ms · peor {timings[-1]:.1f} ms"
    )
    print(f"auto-búsqueda: rowid={top[0]} distancia={top[1]:.6f}")
    print(f"tras borrar 100 chunks: {left} vectores (esperado {N - 100})")
    assert top[0] == 1234 and top[1] < 1e-5
    assert left == N - 100


if __name__ == "__main__":
    main()
