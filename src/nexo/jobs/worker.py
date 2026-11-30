"""Background worker: claims jobs from every workspace database and runs them."""

from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import select

from nexo.ai.provider import AIResponseError, AIUnavailableError, EmbeddingProvider, LLMProvider
from nexo.config import Settings
from nexo.connectors.sync import SYNC_SOURCE, sync_source
from nexo.crypto import keyring
from nexo.ingestion.extractors import ExtractionError
from nexo.ingestion.pipeline import (
    EMBED_DOCUMENT,
    PROCESS_DOCUMENT,
    SEMANTIC_PENDING,
    embed_version,
    process_version,
)
from nexo.jobs import queue
from nexo.knowledge.extraction import EXTRACT_KNOWLEDGE, extract_version
from nexo.search.semantic import ModelMismatchError
from nexo.skills.base import RUN_SKILL
from nexo.storage.db import utcnow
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
    Job,
    SkillRun,
)

log = logging.getLogger("nexo.worker")
GENERIC_ERROR = "Error inesperado durante el procesamiento."
AI_RETRY_DELAY = timedelta(seconds=60)


class Worker:
    def __init__(
        self,
        settings: Settings,
        global_store: GlobalStore,
        workspace_store: WorkspaceStore,
        embedder: EmbeddingProvider | None = None,
        llm: LLMProvider | None = None,
    ) -> None:
        self.settings = settings
        self.global_store = global_store
        self.workspace_store = workspace_store
        self.embedder = embedder
        self.llm = llm

    def _workspaces(self) -> list[str]:
        with self.global_store.session() as s:
            return list(s.scalars(select(Workspace.uuid).where(Workspace.status != "deleted")))

    def run_once(self) -> int:
        """Process every due job in every workspace. Returns the number of jobs run."""
        processed = 0
        if keyring.is_locked(self.settings):
            # Encrypted and locked: nothing can be read until someone logs in.
            self.workspace_store.dispose_all()
            self.global_store.dispose()
            return 0
        for ws_uuid in self._workspaces():
            try:
                handle = self.workspace_store.open(ws_uuid)
            except (WorkspaceNotFoundError, WorkspaceNeedsMigrationError, keyring.LockedError):
                continue
            with handle.session() as session:
                queue.recover_expired(session)
                while (job := queue.claim(session)) is not None:
                    self._run(handle, session, job)
                    processed += 1
        return processed

    def _run(self, handle: WorkspaceHandle, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        if job.kind == PROCESS_DOCUMENT:
            self._process(handle, session, job)
        elif job.kind == EMBED_DOCUMENT:
            self._embed(handle, session, job)
        elif job.kind == EXTRACT_KNOWLEDGE:
            self._extract(handle, session, job)
        elif job.kind == SYNC_SOURCE:
            self._sync(handle, session, job)
        elif job.kind == RUN_SKILL:
            self._skill(session, job)
        else:
            queue.mark_failed(job, "Tipo de trabajo desconocido.")
            session.commit()

    def _skill(self, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        from nexo.skills import ai_skills

        record = session.get(SkillRun, job.target_id)
        if record is not None and record.status == "pending":
            ai_skills.run_queued(session, record, self.llm)
        queue.mark_done(job)
        session.commit()

    def _sync(self, handle: WorkspaceHandle, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        try:
            sync_source(handle, self.settings, job.target_id)
            queue.mark_done(job)
        except Exception:
            session.rollback()
            log.exception("sync failed ws=%s job=%s", handle.uuid, job.id)
            job.attempts = job.max_attempts
            queue.mark_failed(job, GENERIC_ERROR)
        session.commit()

    def _process(self, handle: WorkspaceHandle, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        version = session.get(DocumentVersion, job.target_id)
        if version is not None:
            version.status = STATUS_PROCESSING
            version.status_detail = ""
            session.commit()
        try:
            process_version(handle, session, job.target_id, self.settings)
            if (
                self.embedder is not None
                and version is not None
                and not queue.pending_for(session, EMBED_DOCUMENT, version.id)
            ):
                queue.enqueue(session, EMBED_DOCUMENT, version.id, max_attempts=3)
            queue.mark_done(job)
            session.commit()
            log.info("job done ws=%s job=%s kind=%s", handle.uuid, job.id, job.kind)
        except Exception as exc:
            session.rollback()
            message = str(exc) if isinstance(exc, ExtractionError) else GENERIC_ERROR
            self._log_failure(handle, job, exc)
            exhausted = queue.mark_failed(job, message)
            if version is not None:
                version.status = STATUS_ERROR if exhausted else STATUS_PENDING
                version.status_detail = (
                    message if exhausted else f"{message} Se reintentará automáticamente."
                )
            session.commit()

    def _embed(self, handle: WorkspaceHandle, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        if self.embedder is None:
            queue.mark_failed(job, "No hay modelo de embeddings configurado.")
            job.status = "failed"
            session.commit()
            return
        version = session.get(DocumentVersion, job.target_id)
        try:
            count = embed_version(session, job.target_id, self.embedder)
            queue.mark_done(job)
            session.commit()
            log.info(
                "job done ws=%s job=%s kind=%s chunks=%s", handle.uuid, job.id, job.kind, count
            )
        except AIUnavailableError as exc:
            # The AI being down is not the document's fault: retry later, keep attempts.
            session.rollback()
            job.attempts = max(job.attempts - 1, 0)
            job.status = "pending"
            job.lease_until = None
            job.run_after = utcnow() + AI_RETRY_DELAY
            job.last_error = str(exc)[:500]
            if version is not None:
                version.status_detail = f"{SEMANTIC_PENDING}: {exc}"
            session.commit()
            log.info(
                "job deferred ws=%s job=%s kind=%s ai_unavailable", handle.uuid, job.id, job.kind
            )
        except ModelMismatchError as exc:
            session.rollback()
            job.attempts = job.max_attempts
            queue.mark_failed(job, str(exc))
            if version is not None:
                version.status_detail = str(exc)
            session.commit()
        except Exception as exc:
            session.rollback()
            self._log_failure(handle, job, exc)
            message = (
                "Respuesta no válida del modelo de embeddings."
                if isinstance(exc, AIResponseError)
                else GENERIC_ERROR
            )
            exhausted = queue.mark_failed(job, message)
            if version is not None and exhausted:
                version.status_detail = f"Índice semántico: {message}"
            session.commit()

    def _defer_for_ai(self, session, job: Job, exc: Exception) -> None:  # type: ignore[no-untyped-def]
        """The AI being down is not the document's fault: retry later, keep attempts."""
        session.rollback()
        job.attempts = max(job.attempts - 1, 0)
        job.status = "pending"
        job.lease_until = None
        job.run_after = utcnow() + AI_RETRY_DELAY
        job.last_error = str(exc)[:500]

    def _extract(self, handle: WorkspaceHandle, session, job: Job) -> None:  # type: ignore[no-untyped-def]
        if self.llm is None:
            job.attempts = job.max_attempts
            queue.mark_failed(job, "No hay modelo de chat configurado.")
            session.commit()
            return
        version = session.get(DocumentVersion, job.target_id)
        try:
            stats = extract_version(session, job.target_id, self.llm)
            queue.mark_done(job)
            session.commit()
            log.info(
                "job done ws=%s job=%s kind=%s accepted=%s discarded=%s",
                handle.uuid,
                job.id,
                job.kind,
                stats.accepted,
                stats.discarded,
            )
        except AIUnavailableError as exc:
            self._defer_for_ai(session, job, exc)
            if version is not None:
                version.status_detail = f"Extracción de conocimiento pendiente: {exc}"
            session.commit()
        except Exception as exc:
            session.rollback()
            self._log_failure(handle, job, exc)
            exhausted = queue.mark_failed(job, GENERIC_ERROR)
            if version is not None and exhausted:
                version.status_detail = "Extracción de conocimiento: error inesperado."
            session.commit()

    @staticmethod
    def _log_failure(handle: WorkspaceHandle, job: Job, exc: Exception) -> None:
        log.warning(
            "job failed ws=%s job=%s kind=%s attempt=%s error=%s",
            handle.uuid,
            job.id,
            job.kind,
            job.attempts,
            type(exc).__name__,
        )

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
