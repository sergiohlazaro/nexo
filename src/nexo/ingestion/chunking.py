"""Structure-aware chunking: chunks never cross a page or section boundary."""

from __future__ import annotations

import re
from dataclasses import dataclass

from nexo.ingestion.extractors import Unit

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;:])\s+")


@dataclass(frozen=True)
class ChunkData:
    ordinal: int
    text: str
    page: int | None
    section_path: str
    char_start: int
    char_end: int


def _pieces(paragraph: str, max_chars: int) -> list[str]:
    """Split an oversized paragraph by sentences, then by words, then hard-cut."""
    if len(paragraph) <= max_chars:
        return [paragraph]
    out: list[str] = []
    current = ""
    for part in _SENTENCE_SPLIT.split(paragraph):
        for word in part.split(" ") if len(part) > max_chars else [part]:
            while len(word) > max_chars:
                if current:
                    out.append(current)
                    current = ""
                out.append(word[:max_chars])
                word = word[max_chars:]
            sep = " " if current else ""
            if len(current) + len(sep) + len(word) > max_chars:
                out.append(current)
                current = word
            else:
                current = f"{current}{sep}{word}"
    if current:
        out.append(current)
    return [p for p in out if p.strip()]


def chunk_units(
    units: list[Unit], target_chars: int = 1000, max_chars: int = 1500
) -> list[ChunkData]:
    chunks: list[ChunkData] = []

    for unit in units:
        offset = 0
        buffer = ""
        buffer_start = buffer_end = 0
        for match in re.finditer(r"(?s).+?(?=\n\s*\n|\Z)", unit.text):
            paragraph = match.group().strip()
            if not paragraph:
                continue
            start = unit.text.find(paragraph, offset)
            offset = start + len(paragraph)
            for piece in _pieces(paragraph, max_chars):
                if buffer and len(buffer) + 2 + len(piece) > target_chars:
                    chunks.append(_make(len(chunks), buffer, unit, buffer_start, buffer_end))
                    buffer = ""
                if not buffer:
                    buffer_start = start
                    buffer = piece
                else:
                    buffer = f"{buffer}\n\n{piece}"
                buffer_end = offset
        if buffer:
            chunks.append(_make(len(chunks), buffer, unit, buffer_start, buffer_end))
    return chunks


def _make(ordinal: int, text: str, unit: Unit, start: int, end: int) -> ChunkData:
    """Offsets are those of the source paragraphs in the unit (approximate when a
    paragraph had to be split)."""
    return ChunkData(
        ordinal=ordinal,
        text=text,
        page=unit.page,
        section_path=unit.section_path,
        char_start=start,
        char_end=end,
    )
