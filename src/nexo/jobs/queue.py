"""Persistent job queue stored in each workspace database (ADR 0006)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import DateTime, bindparam, select, text, update
from sqlalchemy.orm import Session

from nexo.storage.db import utcnow
from nexo.storage.workspace_models import Job

LEASE = timedelta(minutes=10)
BACKOFF_BASE_S = 5


def enqueue(session: Session, kind: str, target_id: int, max_attempts: int = 3) -> Job:
    job = Job(kind=kind, target_id=target_id, max_attempts=max_attempts, run_after=utcnow())
    session.add(job)
    return job


def recover_expired(session: Session) -> int:
    """Jobs left `running` by a dead worker go back to `pending`."""
    result = session.execute(
        update(Job)
        .where(Job.status == "running", Job.lease_until < utcnow())
        .values(status="pending", lease_until=None)
    )
    session.commit()
    return result.rowcount or 0


def claim(session: Session) -> Job | None:
    """Atomically claim the next due job. A single UPDATE ... RETURNING statement, so
    two workers can never take the same job."""
    now = utcnow()
    row = session.execute(
        text(
            """
            UPDATE job
               SET status = 'running', attempts = attempts + 1,
                   lease_until = :lease, updated_at = :now
             WHERE status = 'pending' AND id = (
                   SELECT id FROM job
                    WHERE status = 'pending' AND run_after <= :now
                    ORDER BY id LIMIT 1)
            RETURNING id
            """
        ).bindparams(bindparam("now", type_=DateTime), bindparam("lease", type_=DateTime)),
        {"now": now, "lease": now + LEASE},
    ).first()
    session.commit()
    if row is None:
        return None
    return session.get(Job, row.id)


def mark_done(job: Job) -> None:
    job.status = "done"
    job.lease_until = None
    job.last_error = ""


def mark_failed(job: Job, message: str) -> bool:
    """Schedule a retry with exponential backoff. Returns True if no attempts remain."""
    job.last_error = message[:500]
    job.lease_until = None
    if job.attempts >= job.max_attempts:
        job.status = "failed"
        return True
    job.status = "pending"
    job.run_after = utcnow() + timedelta(seconds=BACKOFF_BASE_S * 2 ** (job.attempts - 1))
    return False


def pending_for(session: Session, kind: str, target_id: int) -> Job | None:
    return session.scalar(
        select(Job).where(
            Job.kind == kind, Job.target_id == target_id, Job.status.in_(["pending", "running"])
        )
    )
