from __future__ import annotations

from flask import Blueprint, render_template, request

from nexo.search import lexical
from nexo.services import documents
from nexo.web.helpers import workspace_view

bp = Blueprint("search", __name__)


@bp.get("/w/<ws_uuid>/buscar")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    query = request.args.get("q", "").strip()[:500]
    raw_category = request.args.get("categoria", "")
    category_id = int(raw_category) if raw_category.isdigit() else None
    tag = request.args.get("etiqueta", "").strip()[:60] or None
    include_superseded = request.args.get("anteriores") == "1"
    hits = (
        lexical.search(
            db,
            query,
            category_id=category_id,
            tag=tag,
            include_superseded=include_superseded,
        )
        if query
        else []
    )
    template = "search/_results.html" if request.headers.get("HX-Request") else "search/index.html"
    return render_template(
        template,
        query=query,
        hits=hits,
        categories=documents.categories(db),
        tags=documents.tags_in_use(db),
        selected_category=category_id,
        selected_tag=tag,
        include_superseded=include_superseded,
    )
