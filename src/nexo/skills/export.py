"""Markdown export of a guide, an entity sheet or a conversation (no AI, no links out)."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from nexo.knowledge import service as knowledge
from nexo.knowledge.vocabulary import ENTITY_TYPES, ORIGINS, REVIEW_STATUSES
from nexo.services import conversations, guides
from nexo.storage.workspace_models import Conversation, Entity


def md(text: str) -> str:
    """Plain text for Markdown: no active links, images or HTML from documents or models."""
    text = " ".join((text or "").split())
    text = text.replace("<", "‹").replace(">", "›")
    return re.sub(r"\]\s*\(", "] (", text).replace("![", "! [")


def _filename(title: str) -> str:
    slug = re.sub(r"[^\w-]+", "-", title.lower()).strip("-")[:60] or "nexo"
    return f"{slug}.md"


def guide(session: Session, procedure: Entity) -> tuple[str, str]:
    ctx = guides.guide_context(session, procedure)
    lines = [f"# Guía: {md(procedure.name)}", ""]
    if ctx.owners:
        lines += ["## Responsables y aprobaciones", ""]
        lines += [f"- {label}: {md(who.name)}" for label, who in ctx.owners]
        lines.append("")
    if ctx.tools:
        lines += ["## Herramientas", "", *[f"- {md(t.name)}" for t in ctx.tools], ""]
    lines += ["## Pasos", ""]
    for n, step in enumerate(guides.steps_for(session, procedure), start=1):
        tag = "paso propio" if step.origin == "own" else REVIEW_STATUSES[step.review_status].lower()
        lines.append(f"{n}. {md(step.text)} _({tag})_")
        if step.quote:
            where = f", pág. {step.page}" if step.page else ""
            lines.append(f"   > «{md(step.quote)}»{where}")
    if ctx.documents:
        lines += [
            "",
            "## Documentos de referencia",
            "",
            *[f"- {md(d.title)}" for d in ctx.documents],
        ]
    lines += ["", "_Exportado desde NEXO. Los pasos pendientes no están verificados._"]
    return _filename(procedure.name), "\n".join(lines) + "\n"


def entity(session: Session, item: Entity) -> tuple[str, str]:
    outgoing, incoming = knowledge.entity_relations(session, item)
    lines = [f"# {md(item.name)}", "", f"Tipo: {ENTITY_TYPES.get(item.type, item.type)}", ""]
    for groups in (outgoing, incoming):
        for group in groups:
            lines += [f"## {group.label}", ""]
            for a in group.items:
                other = (
                    a.object_entity.name
                    if a.object_entity and a.subject_id == item.id
                    else (a.subject.name if a.object_entity_id == item.id else a.object_value)
                )
                state = f"{REVIEW_STATUSES[a.review_status]}, {ORIGINS.get(a.origin, a.origin)}"
                lines.append(f"- {md(other)} _({state.lower()})_")
                lines += [f"  > «{md(e.quote)}»" for e in a.evidence]
            lines.append("")
    if not outgoing and not incoming:
        lines.append("Sin relaciones conocidas.")
    return _filename(item.name), "\n".join(lines) + "\n"


def conversation(session: Session, conv: Conversation) -> tuple[str, str]:
    lines = [f"# {md(conv.title)}", ""]
    for msg in conv.messages:
        if msg.role == "user":
            lines += [f"**Pregunta:** {md(msg.content)}", ""]
            continue
        data = conversations.payload(msg)
        statements = data.get("statements") or []
        if statements:
            for st in statements:
                lines.append(f"- {md(st.get('text', ''))} [{', '.join(st.get('citations', []))}]")
        else:
            lines.append(md(data.get("message") or msg.content))
        for src in data.get("sources", []):
            where = f"pág. {src['page']}" if src.get("page") else md(src.get("section_path", ""))
            lines.append(f"  - {src.get('alias')}: {md(src.get('title', ''))} ({where})")
        lines.append("")
    return _filename(conv.title), "\n".join(lines) + "\n"
