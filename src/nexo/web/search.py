from __future__ import annotations

from flask import Blueprint, render_template, request

from nexo.search import lexical
from nexo.web.helpers import workspace_view

bp = Blueprint("search", __name__)


@bp.get("/w/<ws_uuid>/buscar")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    query = request.args.get("q", "").strip()[:500]
    hits = lexical.search(db, query) if query else []
    template = "search/_results.html" if request.headers.get("HX-Request") else "search/index.html"
    return render_template(template, query=query, hits=hits)
