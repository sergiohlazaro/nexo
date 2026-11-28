"""Diagram geometry computed on the server (rendered as inline SVG by templates).

No JavaScript library and no inline styles: colours come from CSS classes, which keeps
the strict CSP and works offline."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.services import guides
from nexo.storage.workspace_models import Assertion, Entity

CODES = {"responsable_de": "R", "aprueba": "A", "participa_en": "C"}
ROW = 46
BOX_H = 34
LEFT_X, LEFT_W = 16, 230
RIGHT_X, RIGHT_W = 470, 250
WIDTH = RIGHT_X + RIGHT_W + 16
MAX_LABEL = 34


def _short(text: str, limit: int = MAX_LABEL) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass
class Node:
    entity_id: int
    label: str
    full: str
    kind: str
    x: int
    y: int
    w: int
    h: int = BOX_H


@dataclass
class Edge:
    path: str
    code: str
    pending: bool
    label_x: int
    label_y: int


@dataclass
class Diagram:
    width: int
    height: int
    nodes: list[Node] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)


def responsibilities(session: Session, include_pending: bool = False) -> Diagram:
    statuses = ["verified", "pending"] if include_pending else ["verified"]
    facts = [
        a
        for a in session.scalars(
            select(Assertion).where(
                Assertion.predicate.in_(list(CODES)),
                Assertion.review_status.in_(statuses),
                Assertion.object_entity_id.isnot(None),
            )
        )
        if a.object_entity is not None
    ]
    actors = sorted(
        {a.subject.id: a.subject for a in facts}.values(), key=lambda e: e.name.casefold()
    )
    activities = sorted(
        {a.object_entity.id: a.object_entity for a in facts}.values(),
        key=lambda e: e.name.casefold(),
    )
    rows = max(len(actors), len(activities), 1)
    diagram = Diagram(width=WIDTH, height=rows * ROW + 24)
    positions: dict[tuple[str, int], Node] = {}
    for side, items, x, w in (
        ("actor", actors, LEFT_X, LEFT_W),
        ("activity", activities, RIGHT_X, RIGHT_W),
    ):
        offset = (rows - len(items)) * ROW // 2  # centre the shorter column
        for i, entity in enumerate(items):
            node = Node(
                entity.id,
                _short(entity.name),
                entity.name,
                f"{side} node--{entity.type}",
                x,
                12 + offset + i * ROW,
                w,
            )
            diagram.nodes.append(node)
            positions[(side, entity.id)] = node
    for a in sorted(facts, key=lambda f: (f.subject.name.casefold(), f.predicate)):
        start = positions[("actor", a.subject.id)]
        end = positions[("activity", a.object_entity.id)]
        x1, y1 = start.x + start.w, start.y + BOX_H // 2
        x2, y2 = end.x, end.y + BOX_H // 2
        mid = (x1 + x2) // 2
        diagram.edges.append(
            Edge(
                path=f"M{x1},{y1} C{mid},{y1} {mid},{y2} {x2 - 6},{y2}",
                code=CODES[a.predicate],
                pending=a.review_status == "pending",
                label_x=mid,
                label_y=(y1 + y2) // 2,
            )
        )
    return diagram


@dataclass
class StepBox:
    number: int
    lines: list[str]
    kind: str
    x: int
    y: int
    w: int
    h: int


def _wrap(text: str, width: int = 52, max_lines: int = 3) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width and current:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = [*lines[: max_lines - 1], _short(" ".join(lines[max_lines - 1 :]), width)]
    return lines


def procedure(session: Session, item: Entity) -> tuple[list[StepBox], int, int]:
    boxes, y, width = [], 16, 560
    for n, step in enumerate(guides.steps_for(session, item), start=1):
        lines = _wrap(step.text)
        h = 22 + 18 * len(lines)
        kind = "own" if step.origin == "own" else step.review_status
        boxes.append(StepBox(n, lines, kind, 40, y, width - 80, h))
        y += h + 30
    return boxes, width, max(y, 60)
