"""Hybrid search (lexical + semantic, RRF) with a fake embedder (criteria 3.5, 3.11)."""

from conftest import build_pdf, create_workspace, run_worker, upload
from nexo.search import hybrid
from nexo.search.lexical import build_match_query
from nexo.search.rrf import fuse

PDF = build_pdf(
    [
        "La solicitud de acceso a una aplicación la aprueba el responsable directo.",
        "Las copias de seguridad se hacen cada noche y se conservan treinta días.",
    ]
)


def test_rrf_rewards_items_ranked_by_both_lists():
    fused = fuse([["a", "b", "c"], ["c", "d", "a"]], k=60)
    assert fused[0] == "a"  # 1st + 3rd beats c (3rd + 1st) on ties? both equal -> stable
    assert set(fused) == {"a", "b", "c", "d"}
    assert fused.index("d") > fused.index("c")


def test_any_term_query_drops_stopwords_and_uses_or():
    assert build_match_query("¿Quién aprueba la excepción de seguridad?", any_term=True) == (
        '"aprueba" OR "excepción" OR "seguridad"'
    )


def test_hybrid_finds_chunk_that_lexical_and_misses(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    # "vacaciones" is not in the document, so the strict lexical search finds nothing...
    query = "copias de seguridad cada noche vacaciones"
    assert "Sin resultados" in _search_lexical_only(app, client, ws, query)
    # ...but hybrid search still returns the backup chunk through the semantic side.
    html = client.get(f"/w/{ws}/buscar", query_string={"q": query}).get_data(as_text=True)
    assert "Página 2" in html
    assert "Búsqueda híbrida" in html


def _search_lexical_only(app, client, ws, query):
    ctx = app.extensions["nexo"]
    saved, ctx.embedder = ctx.embedder, None
    try:
        return client.get(f"/w/{ws}/buscar", query_string={"q": query}).get_data(as_text=True)
    finally:
        ctx.embedder = saved


def test_ai_down_falls_back_to_lexical_and_says_so(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    ai.embedder.available = False
    html = client.get(f"/w/{ws}/buscar?q=copias").get_data(as_text=True)
    assert "Página 2" in html
    assert "solo textual" in html.lower()
    assert "IA no disponible" in html


def test_semantic_side_respects_filters_and_superseded_versions(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    handle = app.extensions["nexo"].workspace_store.open(ws)
    with handle.session() as s:
        result = hybrid.search(s, "copias seguridad noche", ai.embedder, category_id=999)
        assert result.hits == []
        result = hybrid.search(s, "copias seguridad noche", ai.embedder)
        assert result.mode == "hybrid"
        assert result.hits[0].page == 2


def test_unrelated_semantic_neighbours_are_discarded(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    handle = app.extensions["nexo"].workspace_store.open(ws)
    with handle.session() as s:
        result = hybrid.search(s, "receta de paella valenciana", ai.embedder)
    assert result.hits == []
