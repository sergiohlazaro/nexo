"""Background worker: claims jobs from every workspace database and runs them."""

from __future__ import annotations

import logging
import threading
import time

from sqlalchemy import select

from nexo.config import Settings
from nexo.ingestion.extractors import ExtractionError
from nexo.ingestion.pipeline import PROCESS_DOCUMENT, process_version
from nexo.jobs import queue
from nexo.storage.global_models import Workspace
from nexo.storage.stores import (
    GlobalStore,
    WorkspaceHandle,
    WorkspaceNeedsMigrationError,
    WorkspaceNotFoundError,
    WorkspaceStore,
)
from nexo.storage.workspace_models import (
    STATUS_ERROR,
    STATUS_PENDING,
    STATUS_PROCESSING,
    DocumentVersion,
)

log = logging.getLogger("nexo.worker")
GENERIC_ERROR = "Error inesperado durante el procesamiento."


class Worker:
    def __init__(
        self, settings: Settings, global_store: GlobalStore, workspace_store: WorkspaceStore
    ) -> None:
        self.settings = settings
        self.global_store = global_store
        self.workspace_store = workspace_store

    def _workspaces(self) -> list[str]:
        with self.global_store.session() as s:
            return list(s.scalars(select(Workspace.uuid).where(Workspace.status != "deleted")))

    def run_once(self) -> int:
        """Process every due job in every workspace. Returns the number of jobs run."""
        processed = 0
        for ws_uuid in self._workspaces():
            try:
                handle = self.workspace_store.open(ws_uuid)
            except (WorkspaceNotFoundError, WorkspaceNeedsMigrationError):
                continue
            with handle.session() as session:
                queue.recover_expired(session)
                while (job := queue.claim(session)) is not None:
                    self._run(handle, session, job)
                    processed += 1
        return processed

    def _run(self, handle: WorkspaceHandle, session, job) -> None:  # type: ignore[no-untyped-def]
        version = session.get(DocumentVersion, job.target_id)
        if job.kind != PROCESS_DOCUMENT:
            queue.mark_failed(job, "Tipo de trabajo desconocido.")
            session.commit()
            return
        if version is not None:
            version.status = STATUS_PROCESSING
            version.status_detail = ""
            session.commit()
        try:
            process_version(handle, session, job.target_id)
            queue.mark_done(job)
            session.commit()
            log.info("job done ws=%s job=%s kind=%s", handle.uuid, job.id, job.kind)
        except Exception as exc:
            session.rollback()
            message = str(exc) if isinstance(exc, ExtractionError) else GENERIC_ERROR
            log.warning(
                "job failed ws=%s job=%s attempt=%s error=%s",
                handle.uuid,
                job.id,
                job.attempts,
                type(exc).__name__,
            )
            exhausted = queue.mark_failed(job, message)
            if version is not None:
                version.status = STATUS_ERROR if exhausted else STATUS_PENDING
                version.status_detail = (
                    message if exhausted else f"{message} Se reintentará automáticamente."
                )
            session.commit()

    def heartbeat(self) -> None:
        path = self.settings.heartbeat_path
        path.write_text(str(time.time()))
        path.chmod(0o600)

    def run_forever(self, stop: threading.Event, poll_s: float = 1.5) -> None:
        log.info("worker started")
        while not stop.is_set():
            self.heartbeat()
            try:
                self.run_once()
            except Exception:
                log.exception("worker loop error")
            stop.wait(poll_s)
        self.settings.heartbeat_path.unlink(missing_ok=True)
        log.info("worker stopped")


def worker_alive(settings: Settings, max_age_s: float = 10.0) -> bool:
    try:
        return time.time() - settings.heartbeat_path.stat().st_mtime < max_age_s
    except OSError:
        return False
