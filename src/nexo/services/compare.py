"""Deterministic comparison of two documents or versions, section by section (no AI).

Paragraphs are aligned first; a paragraph that was edited (similar enough to its old
version) is shown once, with the words removed and added marked inside it."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.storage.workspace_models import Chunk, DocumentVersion

_PARAGRAPH = re.compile(r"\n\s*\n")
_TOKEN = re.compile(r"\w+|[^\w\s]+|\s+")
SIMILAR = 0.5  # word similarity above which two paragraphs are one edited paragraph

Segment = tuple[str, str]  # (op, text): "=" kept, "-" removed, "+" added


@dataclass
class SectionDiff:
    title: str
    status: str  # same | added | removed | changed
    # (op, paragraph): "=" same, "+" added, "-" removed, "~" edited (new text; the
    # word-level changes are in `words` under the same index)
    lines: list[tuple[str, str]] = field(default_factory=list)
    words: dict[int, list[Segment]] = field(default_factory=dict)

    def old_text(self, index: int) -> str:
        return "".join(t for op, t in self.words.get(index, []) if op != "+")


def word_diff(old: str, new: str) -> list[Segment]:
    """Word-level differences, merging consecutive tokens with the same operation."""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    out: list[Segment] = []

    def push(op: str, text: str) -> None:
        if not text:
            return
        if out and out[-1][0] == op:
            out[-1] = (op, out[-1][1] + text)
        else:
            out.append((op, text))

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if tag == "equal":
            push("=", "".join(a[i1:i2]))
        else:
            push("-", "".join(a[i1:i2]))
            push("+", "".join(b[j1:j2]))
    return out


def _similarity(old: str, new: str) -> float:
    return difflib.SequenceMatcher(a=old.split(), b=new.split(), autojunk=False).ratio()


def _replace_block(diff: SectionDiff, old: list[str], new: list[str]) -> None:
    """Pair edited paragraphs in order; the rest are plain removals and additions."""
    j = 0
    for paragraph in old:
        match = next(
            (k for k in range(j, len(new)) if _similarity(paragraph, new[k]) >= SIMILAR), None
        )
        if match is None:
            diff.lines.append(("-", paragraph))
            continue
        diff.lines.extend(("+", p) for p in new[j:match])
        diff.words[len(diff.lines)] = word_diff(paragraph, new[match])
        diff.lines.append(("~", new[match]))
        j = match + 1
    diff.lines.extend(("+", p) for p in new[j:])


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
            diff = SectionDiff(key, "changed")
            matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
            for tag, i1, i2, j1, j2 in matcher.get_opcodes():
                if tag == "equal":
                    diff.lines.extend(("=", p) for p in old[i1:i2])
                else:
                    _replace_block(diff, old[i1:i2], new[j1:j2])
            result.append(diff)
    return Comparison(result)
