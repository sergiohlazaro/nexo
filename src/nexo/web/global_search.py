"""Cross-workspace search (5.10): explicit, authorized per workspace and audited.

It never runs by default: the user ticks the workspaces to search. Each one is
authorized and searched on its own handle; results are fused with RRF and labelled with
their workspace. The audit event records how many workspaces, never the query text.
"""

from __future__ import annotations

from flask import Blueprint, abort, g, render_template, request

from nexo.search import hybrid
from nexo.search.rrf import fuse
from nexo.services import access, audit, workspaces
from nexo.web.helpers import nexo

bp = Blueprint("global_search", __name__)
PER_WORKSPACE = 10


@bp.get("/buscar-global")
def index():  # type: ignore[no-untyped-def]
    query = request.args.get("q", "").strip()[:500]
    selected = list(dict.fromkeys(request.args.getlist("espacio")))[:20]
    available = workspaces.list_for_user(g.gdb, g.user.id)
    authorized = []
    for ws_uuid in selected:
        try:
            authorized.append(access.authorize(g.gdb, g.user.id, ws_uuid, "read"))
        except (access.NotVisibleError, access.AccessDeniedError):
            abort(404)

    results = []
    if query and authorized:
        ctx = nexo()
        rankings, by_key = [], {}
        for ws in authorized:
            handle = ctx.workspace_store.open(ws.uuid)
            with handle.session() as db:
                found = hybrid.search(db, query, ctx.embedder, limit=PER_WORKSPACE)
            keys = []
            for hit in found.hits:
                key = (ws.uuid, hit.chunk_id)
                by_key[key] = (ws, hit)
                keys.append(key)
            rankings.append(keys)
        results = [by_key[k] for k in fuse(rankings)][:30]
        audit.record(
            g.gdb,
            "cross_search",
            user_id=g.user.id,
            workspaces=len(authorized),
            results=len(results),
        )
        g.gdb.commit()
    return render_template(
        "search/global.html",
        query=query,
        available=available,
        selected={ws.uuid for ws in authorized},
        results=results,
        searched=bool(query and authorized),
        missing_selection=bool(query) and not authorized,
    )
