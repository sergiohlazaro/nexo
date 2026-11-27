"""Document use cases: upload, list, delete, retry. Always scoped to one handle."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import BinaryIO

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from nexo.config import Settings
from nexo.ingestion import storage
from nexo.ingestion.pipeline import PROCESS_DOCUMENT
from nexo.ingestion.validation import UploadRejectedError, detect_kind
from nexo.jobs import queue
from nexo.storage.db import utcnow
from nexo.storage.stores import WorkspaceHandle
from nexo.storage.workspace_models import (
    STATUS_PENDING,
    Chunk,
    Document,
    DocumentVersion,
    Job,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class UploadResult:
    filename: str
    ok: bool
    message: str
    document_id: int | None = None


def safe_display_name(filename: str) -> str:
    """Keep only the last path component of a client-supplied name, for display."""
    name = PureWindowsPath(PurePosixPath(filename or "").name).name.strip()
    name = "".join(ch for ch in name if ch.isprintable())
    return name[:255] or "documento"


def _find_live_duplicate(session: Session, sha256: str) -> Document | None:
    return session.scalar(
        select(Document)
        .join(DocumentVersion)
        .where(DocumentVersion.sha256 == sha256, Document.deleted_at.is_(None))
    )


def upload(
    handle: WorkspaceHandle, settings: Settings, filename: str, stream: BinaryIO
) -> UploadResult:
    """Validate, store and enqueue one uploaded file. Raises storage.TooLargeError."""
    display = safe_display_name(filename)
    spooled = storage.spool(stream, settings.tmp_dir, settings.max_upload_bytes)
    try:
        try:
            kind, mime = detect_kind(display, spooled.path)
        except UploadRejectedError as exc:
            return UploadResult(display, False, str(exc))
        with handle.session() as s:
            duplicate = _find_live_duplicate(s, spooled.sha256)
            if duplicate is not None:
                return UploadResult(
                    display,
                    False,
                    f"Este fichero ya existe en el espacio como «{duplicate.title}».",
                    duplicate.id,
                )
            storage.store(spooled, handle.files_dir)
            try:
                document = Document(title=display)
                version = DocumentVersion(
                    document=document,
                    original_filename=display,
                    kind=kind,
                    mime_type=mime,
                    sha256=spooled.sha256,
                    size_bytes=spooled.size,
                    status=STATUS_PENDING,
                )
                s.add_all([document, version])
                s.flush()
                queue.enqueue(s, PROCESS_DOCUMENT, version.id)
                s.commit()  # document, version and job in one transaction
            except Exception:
                s.rollback()
                storage.remove(handle.files_dir, spooled.sha256)
                raise
            return UploadResult(display, True, "Documento recibido.", document.id)
    finally:
        spooled.path.unlink(missing_ok=True)


def list_documents(session: Session) -> list[Document]:
    return list(
        session.scalars(
            select(Document)
            .where(Document.deleted_at.is_(None))
            .options(selectinload(Document.versions))
            .order_by(Document.created_at.desc(), Document.id.desc())
        )
    )


def get_live(session: Session, document_id: int) -> Document | None:
    doc = session.get(Document, document_id)
    if doc is None or doc.deleted_at is not None:
        return None
    return doc


def chunks_of(session: Session, version_id: int) -> list[Chunk]:
    return list(
        session.scalars(select(Chunk).where(Chunk.version_id == version_id).order_by(Chunk.ordinal))
    )


def original_file(handle: WorkspaceHandle, version: DocumentVersion) -> Path:
    return storage.original_path(handle.files_dir, version.sha256)


def delete_document(handle: WorkspaceHandle, session: Session, document: Document) -> None:
    """Logical delete of the document; physical removal of chunks, index entries
    (FTS triggers), pending jobs and the original file."""
    version_ids = [v.id for v in document.versions]
    session.execute(delete(Chunk).where(Chunk.version_id.in_(version_ids)))
    session.execute(delete(Job).where(Job.target_id.in_(version_ids)))
    for version in document.versions:
        version.chunk_count = 0
    document.deleted_at = utcnow()
    session.commit()
    for version in document.versions:
        storage.remove(handle.files_dir, version.sha256)


def retry(session: Session, document: Document) -> None:
    version = document.current_version
    if version is None or queue.pending_for(session, PROCESS_DOCUMENT, version.id):
        return
    version.status = STATUS_PENDING
    version.status_detail = ""
    queue.enqueue(session, PROCESS_DOCUMENT, version.id)
    session.commit()
