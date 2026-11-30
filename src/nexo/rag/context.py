"""Context construction: per-request aliases (F1…Fn) over retrieved fragments."""

from __future__ import annotations

from dataclasses import dataclass, field

from nexo.search.lexical import SearchHit

# Checked with tests/rag_eval (CALIBRATION.md and REPORT.md, 29-11-2026): 6 fragments
# kept the expected document in the context but answered fewer questions correctly
# (87-89 % vs 92 %) at the same latency, so the original values stay.
MAX_FRAGMENTS = 8
MAX_PER_DOCUMENT = 3
MAX_CHARS = 12_000  # ~3 000 tokens: fits an 8 k context with prompt and answer


@dataclass
class Context:
    by_alias: dict[str, SearchHit] = field(default_factory=dict)
    text: str = ""


def _location(hit: SearchHit) -> str:
    parts = []
    if hit.page:
        parts.append(f"página {hit.page}")
    if hit.section_path:
        parts.append(f"apartado «{hit.section_path}»")
    return ", ".join(parts) or "sin ubicación"


def _sanitize(text: str) -> str:
    # Keep the data delimiters unambiguous: a document cannot close its own block.
    return text.replace("<<<", "«««").replace(">>>", "»»»")


def build(hits: list[SearchHit], max_fragments: int | None = None) -> Context:
    max_fragments = max_fragments or MAX_FRAGMENTS
    context = Context()
    blocks: list[str] = []
    used = 0
    for hit in hits[:max_fragments]:
        alias = f"F{len(context.by_alias) + 1}"
        flags = []
        if hit.superseded:
            flags.append("versión sustituida")
        if hit.expired:
            flags.append("documento caducado")
        header = f"[{alias}] Documento: {_sanitize(hit.title)} · {_location(hit)}"
        if flags:
            header += f" · {', '.join(flags)}"
        block = f"{header}\n<<<\n{_sanitize(hit.text)}\n>>>"
        if used + len(block) > MAX_CHARS and context.by_alias:
            break
        context.by_alias[alias] = hit
        blocks.append(block)
        used += len(block)
    context.text = "\n\n".join(blocks)
    return context
