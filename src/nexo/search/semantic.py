"""Semantic index of one workspace with sqlite-vec (ADR 0004).

The `chunk_vec` virtual table is created on first use, because its dimension depends on
the embedding model. The model and dimension are recorded in `workspace_meta`; vectors
from different models are never mixed (changing model requires reindexing).
Vectors use `rowid = chunk.id` and a trigger removes them in the same transaction as
their chunk.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from nexo.storage.workspace_models import Chunk, WorkspaceMeta

META_MODEL = "embedding_model"
META_DIM = "embedding_dim"


class ModelMismatchError(Exception):
    """The configured embedding model differs from the one the index was built with."""


@dataclass(frozen=True)
class IndexInfo:
    model: str
    dim: int


def _pack(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def index_info(session: Session) -> IndexInfo | None:
    model = session.get(WorkspaceMeta, META_MODEL)
    dim = session.get(WorkspaceMeta, META_DIM)
    if model is None or dim is None:
        return None
    return IndexInfo(model.value, int(dim.value))


def ensure_index(session: Session, model: str, dim: int) -> None:
    """Create the index for `model` if there is none; refuse a different model."""
    info = index_info(session)
    if info is not None:
        if (info.model, info.dim) != (model, dim):
            raise ModelMismatchError(
                f"El índice semántico de este espacio usa «{info.model}» y el modelo "
                f"configurado es «{model}». Reindexa el espacio para cambiar de modelo."
            )
        return
    if not 1 <= dim <= 8192:
        raise ValueError("dimensión de embedding no válida")
    # dim is an int validated above; DDL cannot use bind parameters.
    session.execute(
        text(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS chunk_vec USING vec0("
            f"embedding float[{int(dim)}] distance_metric=cosine)"
        )
    )
    session.execute(
        text(
            "CREATE TRIGGER IF NOT EXISTS chunk_vec_ad AFTER DELETE ON chunk BEGIN "
            "DELETE FROM chunk_vec WHERE rowid = old.id; END"
        )
    )
    session.merge(WorkspaceMeta(key=META_MODEL, value=model))
    session.merge(WorkspaceMeta(key=META_DIM, value=str(dim)))
    session.flush()


def reset_index(session: Session) -> None:
    """Drop all vectors and the model registration (before reindexing)."""
    session.execute(text("DROP TRIGGER IF EXISTS chunk_vec_ad"))
    session.execute(text("DROP TABLE IF EXISTS chunk_vec"))
    for key in (META_MODEL, META_DIM):
        meta = session.get(WorkspaceMeta, key)
        if meta is not None:
            session.delete(meta)
    session.flush()


def chunks_without_vectors(session: Session, version_id: int) -> list[Chunk]:
    if index_info(session) is None:
        return list(
            session.query(Chunk).filter(Chunk.version_id == version_id).order_by(Chunk.ordinal)
        )
    ids = session.execute(
        text(
            "SELECT c.id FROM chunk c WHERE c.version_id = :v "
            "AND NOT EXISTS (SELECT 1 FROM chunk_vec WHERE chunk_vec.rowid = c.id) "
            "ORDER BY c.ordinal"
        ),
        {"v": version_id},
    ).scalars()
    return [session.get(Chunk, i) for i in ids]


def store_vectors(session: Session, pairs: list[tuple[int, list[float]]]) -> None:
    for chunk_id, vector in pairs:
        session.execute(text("DELETE FROM chunk_vec WHERE rowid = :id"), {"id": chunk_id})
        session.execute(
            text("INSERT INTO chunk_vec(rowid, embedding) VALUES (:id, :v)"),
            {"id": chunk_id, "v": _pack(vector)},
        )


def knn(session: Session, vector: list[float], k: int = 30) -> list[tuple[int, float]]:
    """(chunk_id, cosine distance) of the k nearest chunks. Empty if no index yet."""
    if index_info(session) is None:
        return []
    rows = session.execute(
        text(
            "SELECT rowid, distance FROM chunk_vec WHERE embedding MATCH :v AND k = :k "
            "ORDER BY distance"
        ),
        {"v": _pack(vector), "k": k},
    ).all()
    return [(int(r[0]), float(r[1])) for r in rows]


def vector_count(session: Session) -> int:
    if index_info(session) is None:
        return 0
    return int(session.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one())


# --- Incremental processing (Phase 6) ---------------------------------------------------


def vectors_by_text(session: Session, version_id: int) -> dict[str, bytes]:
    """Vectors of a version's chunks keyed by their text (to survive reprocessing)."""
    if index_info(session) is None:
        return {}
    rows = session.execute(
        text(
            "SELECT c.text, v.embedding FROM chunk c JOIN chunk_vec v ON v.rowid = c.id "
            "WHERE c.version_id = :v"
        ),
        {"v": version_id},
    ).all()
    return {r[0]: bytes(r[1]) for r in rows}


def store_blobs(session: Session, pairs: list[tuple[int, bytes]]) -> None:
    for chunk_id, blob in pairs:
        session.execute(text("DELETE FROM chunk_vec WHERE rowid = :id"), {"id": chunk_id})
        session.execute(
            text("INSERT INTO chunk_vec(rowid, embedding) VALUES (:id, :v)"),
            {"id": chunk_id, "v": blob},
        )


def reuse_identical(session: Session, chunks: list[Chunk]) -> list[Chunk]:
    """Copy the vector of any indexed chunk with identical text (e.g. the previous
    version). Returns the chunks that still need embedding."""
    if index_info(session) is None or not chunks:
        return chunks
    remaining = []
    for chunk in chunks:
        blob = session.execute(
            text(
                "SELECT v.embedding FROM chunk c JOIN chunk_vec v ON v.rowid = c.id "
                "WHERE c.text = :t AND c.id != :id LIMIT 1"
            ),
            {"t": chunk.text, "id": chunk.id},
        ).scalar()
        if blob is None:
            remaining.append(chunk)
        else:
            store_blobs(session, [(chunk.id, bytes(blob))])
    return remaining
