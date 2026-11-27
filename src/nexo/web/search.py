from __future__ import annotations

from flask import Blueprint, render_template, request

from nexo.search import hybrid
from nexo.services import documents
from nexo.web.helpers import nexo, workspace_view

bp = Blueprint("search", __name__)


@bp.get("/w/<ws_uuid>/buscar")
@workspace_view("read")
def index(workspace, handle, db):  # type: ignore[no-untyped-def]
    query = request.args.get("q", "").strip()[:500]
    raw_category = request.args.get("categoria", "")
    category_id = int(raw_category) if raw_category.isdigit() else None
    tag = request.args.get("etiqueta", "").strip()[:60] or None
    include_superseded = request.args.get("anteriores") == "1"
    result = (
        hybrid.search(
            db,
            query,
            nexo().embedder,
            category_id=category_id,
            tag=tag,
            include_superseded=include_superseded,
        )
        if query
        else None
    )
    template = "search/_results.html" if request.headers.get("HX-Request") else "search/index.html"
    return render_template(
        template,
        query=query,
        hits=result.hits if result else [],
        result=result,
        categories=documents.categories(db),
        tags=documents.tags_in_use(db),
        selected_category=category_id,
        selected_tag=tag,
        include_superseded=include_superseded,
    )
