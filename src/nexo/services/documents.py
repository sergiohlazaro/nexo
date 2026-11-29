"""Document use cases: upload, versions, metadata, listing, deletion, retry.

Always scoped to one workspace handle/session: nothing here can reach another workspace.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath, PureWindowsPath
from typing import BinaryIO

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from nexo.config import Settings
from nexo.ingestion import storage
from nexo.ingestion.pipeline import EMBED_DOCUMENT, PROCESS_DOCUMENT
from nexo.ingestion.validation import UploadRejectedError, detect_kind
from nexo.jobs import queue
from nexo.search import semantic
from nexo.storage.db import utcnow
from nexo.storage.stores import WorkspaceHandle
from nexo.storage.workspace_models import (
    CONFIDENTIALITY,
    STATUS_PENDING,
    Category,
    Chunk,
    Document,
    DocumentVersion,
    Job,
    Tag,
    document_tag,
)

log = logging.getLogger(__name__)
MAX_TAGS = 20


class MetadataError(ValueError):
    """Invalid metadata. The message is shown to the user."""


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


def _store_version(
    handle: WorkspaceHandle,
    settings: Settings,
    filename: str,
    stream: BinaryIO,
    document_id: int | None,
    version_label: str = "",
) -> UploadResult:
    """Validate, store and enqueue one file, either as a new document or as a new
    version of `document_id`. Raises storage.TooLargeError."""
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
            if document_id is None:
                document = Document(title=display)
                previous = None
            else:
                document = get_live(s, document_id)
                if document is None:
                    return UploadResult(display, False, "El documento ya no existe.")
                previous = document.current_version
            storage.store(spooled, handle.files_dir, handle.file_key)
            try:
                version = DocumentVersion(
                    document=document,
                    original_filename=display,
                    kind=kind,
                    mime_type=mime,
                    sha256=spooled.sha256,
                    size_bytes=spooled.size,
                    status=STATUS_PENDING,
                    version_label=version_label.strip()[:40],
                    supersedes_id=previous.id if previous else None,
                )
                s.add_all([document, version])
                s.flush()
                queue.enqueue(s, PROCESS_DOCUMENT, version.id)
                s.commit()  # document, version and job in one transaction
            except Exception:
                s.rollback()
                storage.remove(handle.files_dir, spooled.sha256)
                raise
            message = "Nueva versión recibida." if previous else "Documento recibido."
            return UploadResult(display, True, message, document.id)
    finally:
        spooled.path.unlink(missing_ok=True)


def upload(
    handle: WorkspaceHandle, settings: Settings, filename: str, stream: BinaryIO
) -> UploadResult:
    return _store_version(handle, settings, filename, stream, document_id=None)


def upload_version(
    handle: WorkspaceHandle,
    settings: Settings,
    document_id: int,
    filename: str,
    stream: BinaryIO,
    version_label: str = "",
) -> UploadResult:
    """The previous version stays current until the new one is processed."""
    return _store_version(handle, settings, filename, stream, document_id, version_label)


# --- Queries -------------------------------------------------------------------------


def list_documents(
    session: Session, category_id: int | None = None, tag: str | None = None
) -> list[Document]:
    stmt = (
        select(Document)
        .where(Document.deleted_at.is_(None))
        .options(selectinload(Document.versions))
        .order_by(Document.created_at.desc(), Document.id.desc())
    )
    if category_id is not None:
        stmt = stmt.where(Document.category_id == category_id)
    if tag:
        stmt = stmt.where(
            Document.id.in_(
                select(document_tag.c.document_id)
                .join(Tag, Tag.id == document_tag.c.tag_id)
                .where(Tag.name == tag)
            )
        )
    return list(session.scalars(stmt))


def get_live(session: Session, document_id: int) -> Document | None:
    doc = session.get(Document, document_id)
    if doc is None or doc.deleted_at is not None:
        return None
    return doc


def get_version(document: Document, version_id: int) -> DocumentVersion | None:
    """A version only if it belongs to this document (never by id alone)."""
    return next((v for v in document.versions if v.id == version_id), None)


def chunks_of(session: Session, version_id: int) -> list[Chunk]:
    return list(
        session.scalars(select(Chunk).where(Chunk.version_id == version_id).order_by(Chunk.ordinal))
    )


def table_of_contents(chunks: list[Chunk]) -> list[tuple[str, int, int | None]]:
    """(section path, first chunk id, page) for each section, in document order."""
    toc: list[tuple[str, int, int | None]] = []
    seen: set[str] = set()
    for chunk in chunks:
        key = chunk.section_path or (f"Página {chunk.page}" if chunk.page else "")
        if key and key not in seen:
            seen.add(key)
            toc.append((key, chunk.id, chunk.page))
    return toc


def categories(session: Session) -> list[Category]:
    return list(session.scalars(select(Category).order_by(Category.name)))


def tags_in_use(session: Session) -> list[Tag]:
    return list(
        session.scalars(
            select(Tag).where(Tag.id.in_(select(document_tag.c.tag_id))).order_by(Tag.name)
        )
    )


def original_file(handle: WorkspaceHandle, version: DocumentVersion):  # type: ignore[no-untyped-def]
    """Context manager yielding a plaintext path of the original (see storage.materialize)."""
    return storage.materialize(handle.files_dir, version.sha256, handle.file_key, handle.tmp_dir)


# --- Changes -------------------------------------------------------------------------


def _parse_date(value: str, label: str) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise MetadataError(f"La fecha «{label}» no es válida.") from exc


def _parse_tags(raw: str) -> list[str]:
    names: dict[str, str] = {}
    for part in (raw or "").split(","):
        name = " ".join(part.split())[:60]
        if name:
            names.setdefault(name.casefold(), name.lower())
    if len(names) > MAX_TAGS:
        raise MetadataError(f"Como máximo {MAX_TAGS} etiquetas por documento.")
    return list(names.values())


def update_metadata(session: Session, document: Document, form: dict[str, str]) -> None:
    title = " ".join((form.get("title") or "").split())[:255]
    if not title:
        raise MetadataError("El título es obligatorio.")
    confidentiality = (form.get("confidentiality") or "").strip()
    if confidentiality and confidentiality not in CONFIDENTIALITY:
        raise MetadataError("Clasificación de confidencialidad no válida.")
    document_date = _parse_date(form.get("document_date", ""), "fecha del documento")
    valid_until = _parse_date(form.get("valid_until", ""), "vigente hasta")
    if document_date and valid_until and valid_until < document_date:
        raise MetadataError("La vigencia no puede terminar antes de la fecha del documento.")
    tag_names = _parse_tags(form.get("tags", ""))

    category_name = " ".join((form.get("category") or "").split())[:80]
    category = None
    if category_name:
        category = session.scalar(select(Category).where(Category.name == category_name))
        if category is None:
            category = Category(name=category_name)
            session.add(category)
            session.flush()

    tags = []
    for name in tag_names:
        tag = session.scalar(select(Tag).where(Tag.name == name))
        if tag is None:
            tag = Tag(name=name)
            session.add(tag)
        tags.append(tag)

    document.title = title
    document.category_id = category.id if category else None
    document.owner_department = " ".join((form.get("owner_department") or "").split())[:120]
    document.confidentiality = confidentiality
    document.document_date = document_date
    document.valid_until = valid_until
    document.tags = tags
    session.commit()


def delete_document(handle: WorkspaceHandle, session: Session, document: Document) -> None:
    """Logical delete of the document; physical removal of chunks, index entries
    (FTS triggers), pending jobs and the originals of every version."""
    version_ids = [v.id for v in document.versions]
    session.execute(delete(Chunk).where(Chunk.version_id.in_(version_ids)))
    session.execute(delete(Job).where(Job.target_id.in_(version_ids)))
    for version in document.versions:
        version.chunk_count = 0
    document.deleted_at = utcnow()
    document.tags = []
    session.flush()
    # Facts whose only source was this document become obsolete (kept for review).
    from nexo.knowledge.service import mark_obsolete_for_versions

    mark_obsolete_for_versions(session, version_ids)
    from nexo.services.personal import forget_target

    forget_target(session, "document", document.id)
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


def reindex_semantic(session: Session) -> int:
    """Drop the semantic index and queue embeddings for every live version with chunks
    (the configured model is registered again on the first job). Returns job count."""
    semantic.reset_index(session)
    session.execute(
        delete(Job).where(Job.kind == EMBED_DOCUMENT, Job.status.in_(["pending", "failed"]))
    )
    version_ids = session.scalars(
        select(DocumentVersion.id)
        .join(Document)
        .where(Document.deleted_at.is_(None), DocumentVersion.chunk_count > 0)
    ).all()
    for version_id in version_ids:
        queue.enqueue(session, EMBED_DOCUMENT, version_id)
    session.commit()
    return len(version_ids)


def request_extraction(session: Session, version_ids: list[int]) -> int:
    """Queue knowledge extraction for these versions (skips those already queued)."""
    from nexo.knowledge.extraction import EXTRACT_KNOWLEDGE

    queued = 0
    for version_id in version_ids:
        if not queue.pending_for(session, EXTRACT_KNOWLEDGE, version_id):
            queue.enqueue(session, EXTRACT_KNOWLEDGE, version_id)
            queued += 1
    session.commit()
    return queued


def extractable_versions(session: Session) -> list[int]:
    """Effective version of every live, processed document."""
    ids = []
    for doc in list_documents(session):
        version = doc.effective_version
        if version is not None and version.chunk_count > 0 and version.superseded_at is None:
            ids.append(version.id)
    return ids
