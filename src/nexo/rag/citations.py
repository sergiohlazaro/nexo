"""Citation validation in code (ADR 0010).

The model's output is untrusted: only aliases that were in *this* request's context
are kept; statements left without a valid citation are reported as unsupported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MAX_STATEMENTS = 25
MAX_TEXT = 2000
_ALIAS = re.compile(r"^\[?\s*[Ff](\d{1,3})\s*\]?$")
# Sentences that only say something is missing from the documents. Small models tend
# to write them as cited statements; they belong in "información no disponible".
_ABSENCE = re.compile(
    r"\bno\s+(?:se\s+)?(?:encuentra|encuentran|encontr\w*|consta|constan|aparece|aparecen|"
    r"menciona|mencionan|indica|indican|especifica|especifican|detalla|detallan|"
    r"proporciona|proporcionan|incluye|incluyen|figura|figuran|recoge|recogen)\b"
    r"|\bno\s+(?:hay|existe|existen|tengo|dispongo\s+de)\s+(?:informaci[oó]n|datos|"
    r"documentaci[oó]n|referencias?)\b"
    r"|\b(?:sin|ninguna)\s+(?:informaci[oó]n|documentaci[oó]n)\b",
    re.IGNORECASE,
)


@dataclass
class Statement:
    text: str
    citations: list[str]


@dataclass
class ValidatedAnswer:
    statements: list[Statement] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)
    dropped_citations: int = 0


def _normalize_alias(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _ALIAS.match(value.strip())
    return f"F{int(match.group(1))}" if match else None


def _clean_text(value: Any) -> str:
    return " ".join(value.split())[:MAX_TEXT] if isinstance(value, str) else ""


def validate(raw: dict[str, Any], valid_aliases: set[str]) -> ValidatedAnswer:
    result = ValidatedAnswer()
    items = raw.get("afirmaciones")
    for item in items[:MAX_STATEMENTS] if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        text = _clean_text(item.get("texto"))
        if not text:
            continue
        if _ABSENCE.search(text):
            result.not_found.append(text)
            continue
        cited = item.get("citas")
        kept: list[str] = []
        for value in cited if isinstance(cited, list) else []:
            alias = _normalize_alias(value)
            if alias in valid_aliases and alias not in kept:
                kept.append(alias)
            elif alias not in kept:
                result.dropped_citations += 1
        if kept:
            result.statements.append(Statement(text, kept))
        else:
            result.unsupported.append(text)
    missing = raw.get("no_encontrado")
    for value in missing[:MAX_STATEMENTS] if isinstance(missing, list) else []:
        text = _clean_text(value)
        if text:
            result.not_found.append(text)
    return result
