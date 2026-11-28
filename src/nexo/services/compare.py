"""Deterministic comparison of two documents or versions, section by section (no AI)."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.storage.workspace_models import Chunk, DocumentVersion

_PARAGRAPH = re.compile(r"\n\s*\n")


@dataclass
class SectionDiff:
    title: str
    status: str  # same | added | removed | changed
    lines: list[tuple[str, str]] = field(default_factory=list)  # (op, paragraph): = + -


@dataclass
class Comparison:
    sections: list[SectionDiff]

    def count(self, status: str) -> int:
        return sum(1 for s in self.sections if s.status == status)


def _sections(session: Session, version: DocumentVersion) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    for chunk in session.scalars(
        select(Chunk).where(Chunk.version_id == version.id).order_by(Chunk.ordinal)
    ):
        key = chunk.section_path or (f"Página {chunk.page}" if chunk.page else "Texto")
        paragraphs = [" ".join(p.split()) for p in _PARAGRAPH.split(chunk.text) if p.strip()]
        sections.setdefault(key, []).extend(paragraphs)
    return sections


def compare(session: Session, a: DocumentVersion, b: DocumentVersion) -> Comparison:
    left, right = _sections(session, a), _sections(session, b)
    order = list(left) + [k for k in right if k not in left]
    result = []
    for key in order:
        old, new = left.get(key), right.get(key)
        if old is None:
            result.append(SectionDiff(key, "added", [("+", p) for p in new or []]))
        elif new is None:
            result.append(SectionDiff(key, "removed", [("-", p) for p in old]))
        elif old == new:
            result.append(SectionDiff(key, "same", [("=", p) for p in old]))
        else:
            lines: list[tuple[str, str]] = []
            matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if tag == "equal":
                    lines.extend(("=", p) for p in old[i1:i2])
                else:
                    lines.extend(("-", p) for p in old[i1:i2])
                    lines.extend(("+", p) for p in new[j1:j2])
            result.append(SectionDiff(key, "changed", lines))
    return Comparison(result)
