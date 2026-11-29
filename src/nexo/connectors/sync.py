"""Synchronise a source into its workspace: new files become documents, changed files
new versions; nothing is ever deleted (missing files are only reported)."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.config import Settings
from nexo.connectors import registry
from nexo.connectors.base import ConnectorError
from nexo.ingestion.storage import TooLargeError
from nexo.services import documents
from nexo.storage.db import utcnow
from nexo.storage.stores import WorkspaceHandle
from nexo.storage.workspace_models import ConnectorItem, ConnectorSource

log = logging.getLogger("nexo.connectors")
SYNC_SOURCE = "sync_source"
MAX_LISTED = 200


@dataclass
class SyncReport:
    imported: int = 0
    new_versions: int = 0
    unchanged: int = 0
    rejected: list[str] = field(default_factory=list)  # "name: reason"
    ignored: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    skipped_deleted: list[str] = field(default_factory=list)
    truncated: bool = False
    error: str = ""

    def to_json(self) -> str:
        data = asdict(self)
        for key in ("rejected", "ignored", "missing", "skipped_deleted"):
            data[key] = data[key][:MAX_LISTED]
        return json.dumps(data, ensure_ascii=False)


def add_source(session: Session, settings: Settings, kind: str, location: str) -> ConnectorSource:
    try:
        connector = registry.get(kind, settings)
    except KeyError as exc:
        raise ConnectorError("Tipo de conector no admitido.") from exc
    normalised = connector.validate(location)
    exists = session.scalar(
        select(ConnectorSource).where(
            ConnectorSource.kind == kind, ConnectorSource.location == normalised
        )
    )
    if exists is not None:
        raise ConnectorError("Esa carpeta ya está sincronizada en este espacio.")
    source = ConnectorSource(kind=kind, location=normalised)
    session.add(source)
    session.flush()
    return source


def _sha256(stream) -> str:  # type: ignore[no-untyped-def]
    digest = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        digest.update(block)
    return digest.hexdigest()


def sync_source(handle: WorkspaceHandle, settings: Settings, source_id: int) -> SyncReport:
    report = SyncReport()
    with handle.session() as s:
        source = s.get(ConnectorSource, source_id)
        if source is None:
            return report
        kind, location = source.kind, source.location
        known = {
            i.rel_path: i
            for i in s.scalars(select(ConnectorItem).where(ConnectorItem.source_id == source_id))
        }
        known_state = {p: (i.sha256, i.document_id) for p, i in known.items()}
        tracked = {doc for _, doc in known_state.values() if doc is not None}
        deleted = {doc for doc in tracked if documents.get_live(s, doc) is None}
    connector = registry.get(kind, settings)
    try:
        listing = connector.list(location)
    except ConnectorError as exc:
        report.error = str(exc)
        _save(handle, source_id, report, {}, "error")
        return report
    report.ignored = listing.ignored
    report.truncated = listing.truncated
    seen: dict[str, tuple[str, int | None]] = {}
    for item in listing.files:
        try:
            with connector.open(location, item) as fh:
                digest = _sha256(fh)
            previous = known_state.get(item.rel_path)
            doc_id = previous[1] if previous else None
            if doc_id is not None and doc_id in deleted:
                report.skipped_deleted.append(item.rel_path)
                seen[item.rel_path] = (digest, doc_id)
                continue
            if previous and previous[0] == digest:
                report.unchanged += 1
                seen[item.rel_path] = previous
                continue
            with connector.open(location, item) as fh:
                if doc_id is None:
                    result = documents.upload(handle, settings, item.name, fh)
                else:
                    result = documents.upload_version(handle, settings, doc_id, item.name, fh)
            if result.ok:
                if doc_id is None:
                    report.imported += 1
                else:
                    report.new_versions += 1
            elif result.document_id is None:
                report.rejected.append(f"{item.rel_path}: {result.message}")
            seen[item.rel_path] = (digest, result.document_id or doc_id)
        except TooLargeError:
            report.rejected.append(f"{item.rel_path}: supera el tamaño máximo")
        except (OSError, ConnectorError):
            report.rejected.append(f"{item.rel_path}: no se ha podido leer")
    if not listing.truncated:
        report.missing = sorted(set(known_state) - set(seen))
    _save(handle, source_id, report, seen, "ok")
    log.info(
        "sync done ws=%s source=%s imported=%s versions=%s",
        handle.uuid,
        source_id,
        report.imported,
        report.new_versions,
    )
    return report


def _save(
    handle: WorkspaceHandle,
    source_id: int,
    report: SyncReport,
    seen: dict[str, tuple[str, int | None]],
    status: str,
) -> None:
    now = utcnow()
    with handle.session() as s:
        source = s.get(ConnectorSource, source_id)
        if source is None:
            return
        items = {i.rel_path: i for i in source.items}
        for rel_path, (digest, doc_id) in seen.items():
            item = items.get(rel_path)
            if item is None:
                s.add(
                    ConnectorItem(
                        source_id=source_id,
                        rel_path=rel_path,
                        sha256=digest,
                        document_id=doc_id,
                        seen_at=now,
                    )
                )
            else:
                item.sha256, item.document_id, item.seen_at = digest, doc_id, now
        source.last_sync_at = now
        source.last_status = status
        source.last_report_json = report.to_json()
        s.commit()
