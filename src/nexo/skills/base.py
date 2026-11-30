"""Skills: small, declared capabilities with validated inputs, structured output and an
execution log (REQUISITOS §G). They have no side effects outside their own log, never
run commands and never act on instructions found in documents."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from nexo.ai.provider import AIUnavailableError
from nexo.storage.workspace_models import SkillRun

log = logging.getLogger("nexo.skills")


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    description: str
    inputs: str
    output: str
    uses_ai: bool


CATALOGUE: dict[str, Skill] = {
    s.key: s
    for s in (
        Skill(
            "raci",
            "Matriz RACI",
            "Quién es responsable, aprueba o participa en cada proceso "
            "o procedimiento, a partir de los hechos verificados.",
            "Incluir pendientes (opcional)",
            "Tabla y CSV",
            False,
        ),
        Skill(
            "summary",
            "Resumen de documento",
            "Resumen breve en el que cada frase cita los "
            "fragmentos del documento que la respaldan.",
            "Un documento",
            "Afirmaciones con citas validadas",
            True,
        ),
        Skill(
            "glossary",
            "Glosario",
            "Términos definidos en un documento, cada uno con su cita literal.",
            "Un documento",
            "Términos con cita validada",
            True,
        ),
        Skill(
            "changes",
            "Cambios entre versiones",
            "Resumen de los cambios entre dos documentos "
            "o versiones sobre la comparación por apartados.",
            "Dos documentos o versiones",
            "Cambios que remiten a apartados reales",
            True,
        ),
        Skill(
            "export",
            "Exportar",
            "Descarga en Markdown de una guía, una ficha o una conversación.",
            "Guía, ficha o conversación",
            "Fichero Markdown",
            False,
        ),
    )
}


class SkillInputError(ValueError):
    """Invalid or missing input (the target does not exist in this workspace)."""


def run(
    session: Session,
    key: str,
    target: str,
    params: dict[str, Any],
    action: Callable[[], tuple[dict[str, Any], str]],
) -> SkillRun:
    """Execute `action` (returns output and model name) and log the run.

    SkillInputError propagates (the caller answers 400/404) and is not logged."""
    started = time.perf_counter()
    record = SkillRun(skill=key, target=target[:200], params_json=json.dumps(params))
    try:
        output, model = action()
        record.status, record.output_json, record.model = (
            "ok",
            json.dumps(output, ensure_ascii=False),
            model,
        )
    except SkillInputError:
        raise
    except AIUnavailableError as exc:
        record.status, record.error = "ai_unavailable", str(exc)[:500]
    except Exception as exc:
        log.warning("skill failed skill=%s error=%s", key, type(exc).__name__)
        record.status, record.error = "error", "Error inesperado al ejecutar la habilidad."
    record.duration_ms = int((time.perf_counter() - started) * 1000)
    session.add(record)
    session.commit()
    return record


def output_of(record: SkillRun) -> dict[str, Any]:
    try:
        data = json.loads(record.output_json or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


RUN_SKILL = "run_skill"  # job kind: a skill run executed by the worker


def start_background(session: Session, key: str, target: str, params: dict[str, Any]) -> SkillRun:
    """Log a pending run and queue it for the worker (long documents)."""
    from nexo.jobs import queue

    record = SkillRun(
        skill=key, target=target[:200], params_json=json.dumps(params), status="pending"
    )
    session.add(record)
    session.flush()
    queue.enqueue(session, RUN_SKILL, record.id, max_attempts=1)
    session.commit()
    return record


def finish_background(
    session: Session, record: SkillRun, action: Callable[[], tuple[dict[str, Any], str]]
) -> None:
    """Run a queued skill in the worker with the same logging as `run`."""
    started = time.perf_counter()
    record.status = "running"
    session.commit()
    try:
        output, model = action()
        record.status, record.output_json, record.model = (
            "ok",
            json.dumps(output, ensure_ascii=False),
            model,
        )
    except SkillInputError:
        record.status, record.error = "error", "El documento ya no está disponible."
    except AIUnavailableError as exc:
        record.status, record.error = "ai_unavailable", str(exc)[:500]
    except Exception as exc:
        log.warning("skill failed skill=%s error=%s", record.skill, type(exc).__name__)
        record.status, record.error = "error", "Error inesperado al ejecutar la habilidad."
    record.duration_ms = int((time.perf_counter() - started) * 1000)
    session.commit()
