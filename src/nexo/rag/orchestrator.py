"""Retrieval-augmented answer for one workspace.

Order of operations (docs/ARCHITECTURE.md §5): the caller has already authorized the
workspace and passes a session bound to it ① → hybrid retrieval → no evidence: stop
without calling the model → context with per-request aliases → structured generation
(no tools) → citation validation in code ② → answer with sources and warnings.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from nexo.ai.provider import AIResponseError, AIUnavailableError, EmbeddingProvider, LLMProvider
from nexo.knowledge import service as knowledge
from nexo.rag import citations, context, prompts
from nexo.search import hybrid

NO_EVIDENCE = (
    "No he encontrado documentación en este espacio que responda a la pregunta. "
    "Prueba con otros términos o comprueba que el documento esté incorporado."
)
NOT_ENOUGH = "No he encontrado documentación suficiente para responder con fundamento."
DEGRADED = (
    "No se ha podido generar una respuesta fiable: el modelo no devolvió una respuesta "
    "válida. Puedes repetir la pregunta o consultar las evidencias encontradas."
)


@dataclass
class Source:
    alias: str
    chunk_id: int
    document_id: int
    version_id: int
    title: str
    kind: str
    page: int | None
    section_path: str
    excerpt: str
    superseded: bool
    expired: bool


@dataclass
class Answer:
    status: str  # ok | no_evidence | ai_unavailable | invalid_response
    message: str = ""
    statements: list[dict[str, Any]] = field(default_factory=list)  # {text, citations}
    unsupported: list[str] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    model: str = ""
    retrieval_mode: str = ""
    # Items registered by the user (e.g. learning to-dos): shown as personal, never cited.
    personal: list[dict[str, Any]] = field(default_factory=list)

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)


def _source(alias: str, hit: Any) -> Source:
    excerpt = hit.text if len(hit.text) <= 400 else hit.text[:400] + "…"
    return Source(
        alias=alias,
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        version_id=hit.version_id,
        title=hit.title,
        kind=hit.kind,
        page=hit.page,
        section_path=hit.section_path,
        excerpt=excerpt,
        superseded=hit.superseded,
        expired=hit.expired,
    )


def answer(
    session: Session,
    question: str,
    embedder: EmbeddingProvider | None,
    llm: LLMProvider | None,
) -> Answer:
    if llm is None:
        return Answer(
            status="ai_unavailable",
            message="IA no disponible: no hay modelo de chat configurado. "
            "La búsqueda textual sigue funcionando.",
        )
    retrieved = hybrid.search(
        session,
        question,
        embedder,
        limit=context.MAX_FRAGMENTS,
        any_term=True,
        max_per_document=context.MAX_PER_DOCUMENT,
        extra_chunk_ids=knowledge.structured_chunk_ids(session, question),
    )
    if not retrieved.hits:
        return Answer(status="no_evidence", message=NO_EVIDENCE, retrieval_mode=retrieved.mode)

    ctx = context.build(retrieved.hits)
    messages = prompts.build_messages(ctx.text, question)
    raw = None
    for _attempt in range(2):  # one retry if the JSON is not valid
        try:
            raw = llm.chat_json(messages, prompts.ANSWER_SCHEMA, prompts.SCHEMA_NAME, 900)
            break
        except AIResponseError:
            continue
        except AIUnavailableError as exc:
            return Answer(
                status="ai_unavailable",
                message=f"{exc} La búsqueda textual sigue funcionando.",
                retrieval_mode=retrieved.mode,
            )
    if raw is None:
        return Answer(
            status="invalid_response",
            message=DEGRADED,
            model=llm.chat_model,
            retrieval_mode=retrieved.mode,
            sources=[_source(a, h) for a, h in ctx.by_alias.items()],
        )

    validated = citations.validate(raw, set(ctx.by_alias))
    cited = [a for a in ctx.by_alias if any(a in s.citations for s in validated.statements)]
    result = Answer(
        status="ok" if validated.statements else "no_evidence",
        message="" if validated.statements else NOT_ENOUGH,
        statements=[{"text": s.text, "citations": s.citations} for s in validated.statements],
        unsupported=validated.unsupported,
        not_found=validated.not_found,
        sources=[_source(a, ctx.by_alias[a]) for a in cited],
        model=llm.chat_model,
        retrieval_mode=retrieved.mode,
    )
    if validated.dropped_citations:
        result.warnings.append(
            f"Se han descartado {validated.dropped_citations} referencias que no "
            "correspondían a fragmentos recuperados."
        )
    if validated.unsupported:
        result.warnings.append(
            "Hay afirmaciones sin respaldo en los documentos: se muestran aparte y no deben "
            "tomarse como hechos."
        )
    for source in result.sources:
        if source.expired:
            result.warnings.append(f"La fuente «{source.title}» está caducada.")
        if source.superseded:
            result.warnings.append(f"La fuente «{source.title}» es una versión sustituida.")
    if retrieved.mode == "lexical" and retrieved.notices:
        result.warnings.extend(retrieved.notices)
    return result
