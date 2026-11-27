"""Document processing executed by the worker: extract -> chunk -> index (FTS5)."""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from nexo.ai.provider import EmbeddingProvider
from nexo.ingestion.chunking import chunk_units
from nexo.ingestion.extractors import extract
from nexo.ingestion.storage import original_path
from nexo.search import semantic
from nexo.storage.db import utcnow
from nexo.storage.stores import WorkspaceHandle
from nexo.storage.workspace_models import (
    STATUS_COMPLETED,
    STATUS_WARNINGS,
    Chunk,
    DocumentVersion,
)

PROCESS_DOCUMENT = "process_document"


def process_version(handle: WorkspaceHandle, session: Session, version_id: int) -> None:
    """Idempotent: re-running replaces the chunks of the version in one transaction.

    Raises ExtractionError (or any exception) on failure; the caller handles retries.
    """
    version = session.get(DocumentVersion, version_id)
    if version is None or version.document.deleted_at is not None:
        return  # deleted while queued: nothing to do
    path = original_path(handle.files_dir, version.sha256)
    extracted = extract(version.kind, path)
    chunks = chunk_units(extracted.units)

    session.execute(delete(Chunk).where(Chunk.version_id == version.id))
    session.add_all(
        Chunk(
            version_id=version.id,
            ordinal=c.ordinal,
            text=c.text,
            page=c.page,
            section_path=c.section_path,
            char_start=c.char_start,
            char_end=c.char_end,
        )
        for c in chunks
    )
    version.chunk_count = len(chunks)
    version.page_count = extracted.page_count
    version.status = STATUS_WARNINGS if extracted.warnings else STATUS_COMPLETED
    version.status_detail = " ".join(extracted.warnings)
    version.processed_at = utcnow()

    # Only now that the new version is searchable do older ones stop being current.
    # Historical versions and their chunks are kept (never deleted automatically).
    older = select(DocumentVersion.id).where(
        DocumentVersion.document_id == version.document_id,
        DocumentVersion.id < version.id,
        DocumentVersion.superseded_at.is_(None),
    )
    superseded_ids = list(session.scalars(older))
    if superseded_ids:
        session.execute(
            update(DocumentVersion)
            .where(DocumentVersion.id.in_(superseded_ids))
            .values(superseded_at=version.processed_at)
        )
        session.flush()
        # Knowledge that only came from the old version goes back to review.
        from nexo.knowledge.service import mark_obsolete_for_versions

        mark_obsolete_for_versions(session, superseded_ids)


EMBED_DOCUMENT = "embed_document"
SEMANTIC_PENDING = "Índice semántico pendiente"


def embed_version(session: Session, version_id: int, embedder: EmbeddingProvider) -> int:
    """Embed the chunks of a version that still lack a vector. Returns how many.

    Raises AIUnavailableError (retry later) or ModelMismatchError (needs reindexing).
    Checks the model before computing anything, so vectors are never mixed."""
    version = session.get(DocumentVersion, version_id)
    if version is None or version.document.deleted_at is not None:
        return 0
    info = semantic.index_info(session)
    if info is not None and info.model != embedder.model:
        raise semantic.ModelMismatchError(
            f"El índice semántico de este espacio usa «{info.model}» y el modelo configurado "
            f"es «{embedder.model}». Reindexa el espacio para cambiar de modelo."
        )
    chunks = semantic.chunks_without_vectors(session, version_id)
    if chunks:
        vectors = embedder.embed([c.text for c in chunks])
        semantic.ensure_index(session, embedder.model, len(vectors[0]))
        semantic.store_vectors(session, [(c.id, v) for c, v in zip(chunks, vectors, strict=True)])
    if version.status_detail.startswith(SEMANTIC_PENDING) or "Reindexa" in version.status_detail:
        version.status_detail = ""
    return len(chunks)
