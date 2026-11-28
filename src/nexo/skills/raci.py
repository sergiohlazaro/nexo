"""RACI matrix built deterministically from the knowledge base (no AI)."""

from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nexo.storage.workspace_models import Assertion

CODES = {"responsable_de": "R", "aprueba": "A", "participa_en": "C"}
ACTIVITY_TYPES = ("proceso", "procedimiento", "politica")


def build(session: Session, include_pending: bool = False) -> dict[str, Any]:
    statuses = ["verified", "pending"] if include_pending else ["verified"]
    rows: dict[int, dict[str, Any]] = {}
    columns: dict[int, dict[str, Any]] = {}
    for a in session.scalars(
        select(Assertion).where(
            Assertion.predicate.in_(list(CODES)),
            Assertion.review_status.in_(statuses),
            Assertion.object_entity_id.isnot(None),
        )
    ):
        activity, actor = a.object_entity, a.subject
        if activity is None or activity.type not in ACTIVITY_TYPES:
            continue
        columns.setdefault(actor.id, {"id": actor.id, "name": actor.name, "type": actor.type})
        row = rows.setdefault(
            activity.id,
            {"id": activity.id, "name": activity.name, "type": activity.type, "cells": {}},
        )
        cell = row["cells"].setdefault(str(actor.id), {"codes": [], "pending": False})
        code = CODES[a.predicate]
        if code not in cell["codes"]:
            cell["codes"].append(code)
            cell["codes"].sort(key="RAC".index)
        cell["pending"] = cell["pending"] or a.review_status == "pending"
    return {
        "columns": sorted(columns.values(), key=lambda c: c["name"].casefold()),
        "rows": sorted(rows.values(), key=lambda r: r["name"].casefold()),
        "include_pending": include_pending,
    }


def _safe(value: str) -> str:
    """Neutralize spreadsheet formula injection (=, +, -, @, tab, CR)."""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def to_csv(matrix: dict[str, Any]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Actividad", "Tipo", *(_safe(c["name"]) for c in matrix["columns"])])
    for row in matrix["rows"]:
        cells = []
        for col in matrix["columns"]:
            cell = row["cells"].get(str(col["id"]))
            text = "/".join(cell["codes"]) + ("?" if cell["pending"] else "") if cell else ""
            cells.append(text)
        writer.writerow([_safe(row["name"]), row["type"], *cells])
    return out.getvalue()
