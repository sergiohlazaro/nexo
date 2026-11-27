"""Text normalization used to compare names and quotes with the source fragment."""

from __future__ import annotations

import re
import unicodedata

_NON_WORD = re.compile(r"[^\w@]+")


def normalize(text: str) -> str:
    """Case-, accent- and spacing-insensitive form: 'Comité  de Riesgos' -> 'comite de riesgos'."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_NON_WORD.sub(" ", stripped.casefold()).split())


def contains(haystack_normalized: str, needle: str) -> bool:
    """Whole-word containment of a normalized needle in an already normalized text."""
    n = normalize(needle)
    return bool(n) and f" {n} " in f" {haystack_normalized} "
