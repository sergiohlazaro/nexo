"""Lexical search with FTS5/BM25 inside one workspace (ADR 0003)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from markupsafe import Markup, escape
from sqlalchemy import text
from sqlalchemy.orm import Session

_SPLIT = re.compile(r"[\s\"'():*^+{}\[\],;]+")
_WORD = re.compile(r"\w")
_EDGE_PUNCT = "¿?¡!.:"
_HL_OPEN, _HL_CLOSE = "\x02", "\x03"  # control characters are removed at extraction
MAX_TERMS = 20
SNIPPET_CHARS = 260

# Very common Spanish words that carry no meaning in a question (only used for the
# any-term mode that feeds the assistant; the search page keeps every term).
STOPWORDS = frozenset(
    """a al algo como con cual cuales cuando de del donde el ella ellos en es esta este
    esto ha hay la las le les lo los me mi mis o para pero por que qué quien quién quienes
    se si sin sobre su sus te tengo tiene tu un una unas uno unos y ya cómo cuál dónde
    cuándo debo puedo hacer hace hago explica explícame dime""".split()  # noqa: SIM905
)


def _terms(raw: str) -> list[str]:
    terms = []
    for token in _SPLIT.split(raw or ""):
        token = token.strip(_EDGE_PUNCT)
        if _WORD.search(token):
            terms.append(token)
    return terms[:MAX_TERMS]


def build_match_query(raw: str, *, any_term: bool = False) -> str | None:
    """Turn free text into a safe FTS5 query: every term quoted.

    Default: all terms must appear (implicit AND), for the search page.
    `any_term`: stopwords dropped and terms joined with OR, for natural-language
    questions (ranking by BM25 does the rest).
    The user can never inject FTS5 syntax (NEAR, OR, column filters, prefixes).
    """
    terms = _terms(raw)
    if any_term:
        terms = [t for t in terms if t.lower() not in STOPWORDS]
    if not terms:
        return None
    quoted = ['"' + t.replace('"', '""') + '"' for t in terms]
    return (" OR " if any_term else " ").join(quoted)


@dataclass(frozen=True)
class SearchHit:
    chunk_id: int
    document_id: int
    version_id: int
    title: str
    kind: str
    page: int | None
    section_path: str
    section_html: Markup  # section path with matched terms highlighted (escaped)
    snippet: Markup
    superseded: bool
    version_label: str
    expired: bool
    text: str = ""  # full chunk text (used to build the assistant's context)


def _highlight(snippet: str) -> Markup:
    escaped = str(escape(snippet))
    return Markup(escaped.replace(_HL_OPEN, "<mark>").replace(_HL_CLOSE, "</mark>"))  # noqa: S704


def _filters(
    category_id: int | None, tag: str | None, include_superseded: bool
) -> tuple[list[str], dict[str, Any]]:
    """Fixed SQL fragments chosen by flags; every value goes through bind parameters."""
    filters = ["d.deleted_at IS NULL"]
    params: dict[str, Any] = {}
    if not include_superseded:
        filters.append("v.superseded_at IS NULL")
    if category_id is not None:
        filters.append("d.category_id = :category_id")
        params["category_id"] = category_id
    if tag:
        filters.append(
            "d.id IN (SELECT dt.document_id FROM document_tag dt"
            " JOIN tag t ON t.id = dt.tag_id WHERE t.name = :tag)"
        )
        params["tag"] = tag
    return filters, params


def _hit(r: Any, snippet: Markup, section_html: Markup, today: str) -> SearchHit:
    return SearchHit(
        chunk_id=r.chunk_id,
        document_id=r.document_id,
        version_id=r.version_id,
        title=r.title,
        kind=r.kind,
        page=r.page,
        section_path=r.section_path,
        section_html=section_html,
        snippet=snippet,
        superseded=r.superseded_at is not None,
        version_label=r.version_label or "",
        expired=bool(r.valid_until) and str(r.valid_until) < today,
        text=r.text,
    )


_COLUMNS = """c.id AS chunk_id, d.id AS document_id, v.id AS version_id, d.title, v.kind,
              c.page, c.section_path, c.text, v.superseded_at, v.version_label, d.valid_until"""


def search(
    session: Session,
    raw_query: str,
    limit: int = 20,
    *,
    any_term: bool = False,
    category_id: int | None = None,
    tag: str | None = None,
    include_superseded: bool = False,
) -> list[SearchHit]:
    """Search one workspace. Superseded versions are excluded unless asked for."""
    match = build_match_query(raw_query, any_term=any_term)
    if match is None:
        return []
    filters, params = _filters(category_id, tag, include_superseded)
    filters.insert(0, "chunk_fts MATCH :match")
    params.update(match=match, limit=limit, hl_open=_HL_OPEN, hl_close=_HL_CLOSE)
    sql = f"""
        SELECT {_COLUMNS},
               snippet(chunk_fts, 0, :hl_open, :hl_close, '…', 32) AS snippet,
               highlight(chunk_fts, 1, :hl_open, :hl_close) AS section_hl
          FROM chunk_fts
          JOIN chunk c ON c.id = chunk_fts.rowid
          JOIN document_version v ON v.id = c.version_id
          JOIN document d ON d.id = v.document_id
         WHERE {" AND ".join(filters)}
         ORDER BY bm25(chunk_fts, 1.0, 2.0)
         LIMIT :limit
    """  # noqa: S608 - only fixed fragments are interpolated
    today = date.today().isoformat()
    return [
        _hit(r, _highlight(r.snippet), _highlight(r.section_hl or ""), today)
        for r in session.execute(text(sql), params).all()
    ]


def hits_for_chunks(
    session: Session,
    chunk_ids: list[int],
    *,
    category_id: int | None = None,
    tag: str | None = None,
    include_superseded: bool = False,
) -> list[SearchHit]:
    """SearchHits for given chunks (e.g. semantic neighbours), keeping their order and
    applying the same filters as the lexical search."""
    if not chunk_ids:
        return []
    filters, params = _filters(category_id, tag, include_superseded)
    placeholders = ", ".join(f":c{i}" for i in range(len(chunk_ids)))
    params.update({f"c{i}": cid for i, cid in enumerate(chunk_ids)})
    filters.insert(0, f"c.id IN ({placeholders})")
    sql = f"""
        SELECT {_COLUMNS}
          FROM chunk c
          JOIN document_version v ON v.id = c.version_id
          JOIN document d ON d.id = v.document_id
         WHERE {" AND ".join(filters)}
    """  # noqa: S608 - placeholders and fixed fragments only
    rows = {r.chunk_id: r for r in session.execute(text(sql), params).all()}
    today = date.today().isoformat()
    hits = []
    for cid in chunk_ids:
        r = rows.get(cid)
        if r is None:
            continue
        excerpt = r.text if len(r.text) <= SNIPPET_CHARS else r.text[:SNIPPET_CHARS] + "…"
        hits.append(_hit(r, escape(excerpt), escape(r.section_path), today))
    return hits
