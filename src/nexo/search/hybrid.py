"""Hybrid retrieval in one workspace: FTS5 (BM25) + sqlite-vec, fused with RRF.

The caller passes a session bound to the authorized workspace only; nothing here can
reach another workspace. Without AI (or without a matching index) it degrades to
lexical search and says why.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from nexo.ai.provider import AIResponseError, AIUnavailableError, EmbeddingProvider
from nexo.search import lexical, semantic
from nexo.search.lexical import SearchHit
from nexo.search.rrf import fuse

CANDIDATES = 30
# Cosine distance above which a semantic neighbour is considered unrelated. Calibrated
# with bge-m3 (tests/rag_eval/CALIBRATION.md): the nearest fragment of every answerable
# question was at most 0.53 away and recall did not change between 0.55 and 0.80, so the
# loose value is kept; unanswerable questions overlap that range (0.32-0.76), so the
# threshold cannot detect them: the "no evidence" answer comes from the model and the
# citation check.
MAX_DISTANCE = 0.70


@dataclass
class HybridResult:
    hits: list[SearchHit]
    mode: str  # "hybrid" | "lexical"
    notices: list[str] = field(default_factory=list)


def search(
    session: Session,
    query: str,
    embedder: EmbeddingProvider | None,
    *,
    limit: int = 20,
    any_term: bool = False,
    max_per_document: int | None = None,
    category_id: int | None = None,
    tag: str | None = None,
    include_superseded: bool = False,
    extra_chunk_ids: list[int] | None = None,
) -> HybridResult:
    """`extra_chunk_ids`: a third ranking (e.g. evidence of verified knowledge)."""
    filters = {"category_id": category_id, "tag": tag, "include_superseded": include_superseded}
    lexical_hits = lexical.search(session, query, limit=CANDIDATES, any_term=any_term, **filters)
    notices: list[str] = []
    semantic_hits: list[SearchHit] = []
    mode = "lexical"

    info = semantic.index_info(session)
    if embedder is None:
        notices.append("No hay modelo de embeddings configurado: búsqueda solo textual.")
    elif info is None:
        notices.append("El índice semántico de este espacio aún no se ha creado.")
    elif info.model != embedder.model:
        notices.append(
            "El modelo de embeddings configurado no coincide con el del índice: reindexa el "
            "espacio. Búsqueda solo textual."
        )
    else:
        try:
            (vector,) = embedder.embed([query], query=True)
        except (AIUnavailableError, AIResponseError) as exc:
            notices.append(f"{exc} Búsqueda solo textual.")
        else:
            neighbours = [
                cid
                for cid, distance in semantic.knn(session, vector, k=CANDIDATES * 2)
                if distance <= MAX_DISTANCE
            ]
            semantic_hits = lexical.hits_for_chunks(session, neighbours, **filters)[:CANDIDATES]
            mode = "hybrid"

    structured_hits = (
        lexical.hits_for_chunks(session, extra_chunk_ids, **filters) if extra_chunk_ids else []
    )
    by_id = {h.chunk_id: h for h in structured_hits}
    by_id.update({h.chunk_id: h for h in semantic_hits})
    by_id.update({h.chunk_id: h for h in lexical_hits})  # prefer highlighted snippets
    fused = fuse(
        [
            [h.chunk_id for h in lexical_hits],
            [h.chunk_id for h in semantic_hits],
            [h.chunk_id for h in structured_hits],
        ]
    )

    hits: list[SearchHit] = []
    per_document: dict[int, int] = {}
    for chunk_id in fused:
        hit = by_id[chunk_id]
        if max_per_document is not None:
            if per_document.get(hit.document_id, 0) >= max_per_document:
                continue
            per_document[hit.document_id] = per_document.get(hit.document_id, 0) + 1
        hits.append(hit)
        if len(hits) >= limit:
            break
    return HybridResult(hits=hits, mode=mode, notices=notices)
