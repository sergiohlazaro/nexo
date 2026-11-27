"""Semantic index per workspace (criteria 3.2, 3.3, 3.4) with a fake embedder."""

import io
from datetime import timedelta

from sqlalchemy import select, text

from conftest import FakeEmbedder, build_pdf, create_workspace, run_worker, upload
from nexo.search import semantic
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import Chunk, DocumentVersion, Job

PDF = build_pdf(
    [
        "La solicitud de acceso a una aplicación la aprueba el responsable directo.",
        "Las copias de seguridad se hacen cada noche y se conservan treinta días.",
    ]
)


def handle(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def vector_count(app, ws) -> int:
    with handle(app, ws).session() as s:
        if not semantic.index_info(s):
            return 0
        return s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one()


def chunk_count(app, ws) -> int:
    with handle(app, ws).session() as s:
        return len(s.scalars(select(Chunk)).all())


def test_processed_chunks_get_vectors_and_model_is_registered(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    assert chunk_count(app, ws) == 2
    assert vector_count(app, ws) == 2
    with handle(app, ws).session() as s:
        info = semantic.index_info(s)
    assert info.model == "fake-emb"
    assert info.dim == FakeEmbedder.dim


def test_without_ai_document_is_searchable_and_embedding_is_retried(app, client, ai):
    ai.embedder.available = False
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    assert "Página 2" in client.get(f"/w/{ws}/buscar?q=copias").get_data(as_text=True)
    assert vector_count(app, ws) == 0
    with handle(app, ws).session() as s:
        job = s.scalars(select(Job).where(Job.kind == "embed_document")).one()
        assert job.status == "pending"
        assert job.attempts == 0  # AI downtime never exhausts retries
        assert job.run_after > utcnow()
        version = s.scalars(select(DocumentVersion)).one()
        assert version.status == "completed"
        assert "semántico" in version.status_detail

    ai.embedder.available = True
    with handle(app, ws).session() as s:
        for job in s.scalars(select(Job)):
            job.run_after = utcnow() - timedelta(seconds=1)
        s.commit()
    run_worker(app)
    assert vector_count(app, ws) == 2
    with handle(app, ws).session() as s:
        assert s.scalars(select(DocumentVersion)).one().status_detail == ""


def test_deleting_document_removes_its_vectors(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    with handle(app, ws).session() as s:
        doc_id = s.scalars(select(DocumentVersion)).one().document_id
    client.post(f"/w/{ws}/documentos/{doc_id}/eliminar")
    assert vector_count(app, ws) == 0


def test_reprocessing_refreshes_vectors_without_duplicates(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    with handle(app, ws).session() as s:
        doc_id = s.scalars(select(DocumentVersion)).one().document_id
    client.post(f"/w/{ws}/documentos/{doc_id}/reintentar")
    run_worker(app)
    assert vector_count(app, ws) == chunk_count(app, ws) == 2


def test_vectors_of_another_model_are_never_mixed(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    # The configured model changes (and its dimension): new chunks are not embedded.
    ai.embedder = FakeEmbedder(model="otro-modelo", dim=128)
    upload(client, ws, "b.md", b"# Nuevo\n\nTexto nuevo sobre vacaciones.\n")
    run_worker(app)
    assert vector_count(app, ws) == 2
    with handle(app, ws).session() as s:
        version = s.scalars(select(DocumentVersion).order_by(DocumentVersion.id.desc())).first()
        assert "reindexa" in version.status_detail.lower()

    # Reindexing rebuilds the index with the new model for every document.
    resp = client.post(f"/w/{ws}/reindexar-semantico")
    assert resp.status_code == 302
    run_worker(app)
    with handle(app, ws).session() as s:
        info = semantic.index_info(s)
    assert (info.model, info.dim) == ("otro-modelo", 128)
    assert vector_count(app, ws) == chunk_count(app, ws) == 3


def test_semantic_knn_finds_related_chunk(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    upload(client, ws, "b.md", io.BytesIO(b"# Otro\n\nEl comedor abre a las 13:00.\n").read())
    run_worker(app)
    with handle(app, ws).session() as s:
        (query_vec,) = ai.embedder.embed(["copias de seguridad noche"], query=True)
        hits = semantic.knn(s, query_vec, k=3)
        best = s.get(Chunk, hits[0][0])
    assert "copias de seguridad" in best.text


def test_dashboard_shows_semantic_index_status(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", PDF)
    run_worker(app)
    html = client.get(f"/w/{ws}/").get_data(as_text=True)
    assert "Índice semántico" in html
    assert "fake-emb" in html
    assert 'data-stat="vectors">2<' in html
