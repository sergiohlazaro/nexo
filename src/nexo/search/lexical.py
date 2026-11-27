"""Lexical search with FTS5/BM25 inside one workspace (ADR 0003)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from markupsafe import Markup, escape
from sqlalchemy import text
from sqlalchemy.orm import Session

_SPLIT = re.compile(r"[\s\"'():*^+{}\[\],;]+")
_WORD = re.compile(r"\w")
_HL_OPEN, _HL_CLOSE = "\x02", "\x03"  # cannot appear in extracted text after escaping
MAX_TERMS = 20


def build_match_query(raw: str) -> str | None:
    """Turn free text into a safe FTS5 query: every term quoted, implicit AND.

    The user cannot inject FTS5 syntax (NEAR, OR, column filters, prefixes).
    """
    terms = [t for t in _SPLIT.split(raw or "") if _WORD.search(t)][:MAX_TERMS]
    if not terms:
        return None
    return " ".join('"' + t.replace('"', '""') + '"' for t in terms)


@dataclass(frozen=True)
class SearchHit:
    chunk_id: int
    document_id: int
    title: str
    kind: str
    page: int | None
    section_path: str
    section_html: Markup  # section path with matched terms highlighted (escaped)
    snippet: Markup


def _highlight(snippet: str) -> Markup:
    escaped = str(escape(snippet))
    return Markup(escaped.replace(_HL_OPEN, "<mark>").replace(_HL_CLOSE, "</mark>"))  # noqa: S704


def search(session: Session, raw_query: str, limit: int = 20) -> list[SearchHit]:
    match = build_match_query(raw_query)
    if match is None:
        return []
    rows = session.execute(
        text(
            """
            SELECT c.id AS chunk_id, d.id AS document_id, d.title, v.kind,
                   c.page, c.section_path,
                   snippet(chunk_fts, 0, :hl_open, :hl_close, '…', 32) AS snippet,
                   highlight(chunk_fts, 1, :hl_open, :hl_close) AS section_hl
              FROM chunk_fts
              JOIN chunk c ON c.id = chunk_fts.rowid
              JOIN document_version v ON v.id = c.version_id
              JOIN document d ON d.id = v.document_id
             WHERE chunk_fts MATCH :match AND d.deleted_at IS NULL
             ORDER BY bm25(chunk_fts, 1.0, 2.0)
             LIMIT :limit
            """
        ),
        {"match": match, "limit": limit, "hl_open": _HL_OPEN, "hl_close": _HL_CLOSE},
    ).all()
    return [
        SearchHit(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            title=r.title,
            kind=r.kind,
            page=r.page,
            section_path=r.section_path,
            section_html=_highlight(r.section_hl or ""),
            snippet=_highlight(r.snippet),
        )
        for r in rows
    ]
