"""Lexical search with FTS5/BM25 inside one workspace (ADR 0003)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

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


def _highlight(snippet: str) -> Markup:
    escaped = str(escape(snippet))
    return Markup(escaped.replace(_HL_OPEN, "<mark>").replace(_HL_CLOSE, "</mark>"))  # noqa: S704


def search(
    session: Session,
    raw_query: str,
    limit: int = 20,
    *,
    category_id: int | None = None,
    tag: str | None = None,
    include_superseded: bool = False,
) -> list[SearchHit]:
    """Search one workspace. Superseded versions are excluded unless asked for."""
    match = build_match_query(raw_query)
    if match is None:
        return []
    # Fixed SQL fragments chosen by flags; every value goes through bind parameters.
    filters = ["chunk_fts MATCH :match", "d.deleted_at IS NULL"]
    params: dict[str, object] = {
        "match": match,
        "limit": limit,
        "hl_open": _HL_OPEN,
        "hl_close": _HL_CLOSE,
    }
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
    sql = f"""
        SELECT c.id AS chunk_id, d.id AS document_id, v.id AS version_id, d.title, v.kind,
               c.page, c.section_path, v.superseded_at, v.version_label, d.valid_until,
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
    rows = session.execute(text(sql), params).all()
    today = date.today().isoformat()
    return [
        SearchHit(
            chunk_id=r.chunk_id,
            document_id=r.document_id,
            version_id=r.version_id,
            title=r.title,
            kind=r.kind,
            page=r.page,
            section_path=r.section_path,
            section_html=_highlight(r.section_hl or ""),
            snippet=_highlight(r.snippet),
            superseded=r.superseded_at is not None,
            version_label=r.version_label or "",
            expired=bool(r.valid_until) and str(r.valid_until) < today,
        )
        for r in rows
    ]
