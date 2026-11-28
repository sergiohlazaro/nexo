"""Incremental processing (criteria 6.9–6.11)."""

import io
import re

from sqlalchemy import select, text

from conftest import create_workspace, run_worker, upload
from nexo.knowledge import service as knowledge
from nexo.knowledge.extraction import Fact
from nexo.storage.workspace_models import Assertion, Chunk, Document, DocumentVersion

V1 = (
    "# Norma sintética\n\n"
    "## Alcance\n\nAplica a todas las aplicaciones internas de la organización.\n\n"
    "## Aprobación\n\nLas excepciones las aprueba el Comité de Riesgos Tecnológicos.\n\n"
    "## Plazos\n\nLas solicitudes se atienden en cinco días.\n"
).encode()
V2 = (
    "# Norma sintética\n\n"
    "## Alcance\n\nAplica a todas las aplicaciones internas de la organización.\n\n"
    "## Aprobación\n\nLas excepciones las aprueba el Comité de Riesgos Tecnológicos.\n\n"
    "## Plazos\n\nLas solicitudes se atienden en dos días.\n"
).encode()


def store(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def vectors(app, ws):
    with store(app, ws).session() as s:
        return s.execute(text("SELECT count(*) FROM chunk_vec")).scalar_one()


def new_version(client, ws, doc_id, data):
    client.post(
        f"/w/{ws}/documentos/{doc_id}/version",
        data={"file": (io.BytesIO(data), "norma_v2.md")},
        content_type="multipart/form-data",
    )


def setup(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "norma.md", V1)
    run_worker(app)
    with store(app, ws).session() as s:
        doc_id = s.scalar(select(Document.id))
    return ws, doc_id


def test_reprocessing_reuses_vectors_of_identical_text(app, client, ai):
    ws, doc_id = setup(app, client, ai)
    first = len(ai.embedder.embedded)
    assert first == 3 and vectors(app, ws) == 3
    client.post(f"/w/{ws}/documentos/{doc_id}/reintentar")
    run_worker(app)
    assert len(ai.embedder.embedded) == first  # nothing recomputed
    assert vectors(app, ws) == 3


def test_new_version_only_embeds_changed_fragments(app, client, ai):
    ws, doc_id = setup(app, client, ai)
    ai.embedder.embedded.clear()
    new_version(client, ws, doc_id, V2)
    run_worker(app)
    assert len(ai.embedder.embedded) == 1
    assert "dos días" in ai.embedder.embedded[0]
    with store(app, ws).session() as s:
        new_v = s.scalars(select(DocumentVersion).order_by(DocumentVersion.id.desc())).first()
        n_new = len(s.scalars(select(Chunk).where(Chunk.version_id == new_v.id)).all())
        with_vec = s.execute(
            text(
                "SELECT count(*) FROM chunk c JOIN chunk_vec v ON v.rowid = c.id "
                "WHERE c.version_id = :v"
            ),
            {"v": new_v.id},
        ).scalar_one()
    assert with_vec == n_new == 3


def _record(app, ws, subject, predicate, obj, quote):
    with store(app, ws).session() as s:
        version = s.scalars(select(DocumentVersion)).first()
        chunk = next(
            c
            for c in s.scalars(select(Chunk).where(Chunk.version_id == version.id))
            if quote in c.text
        )
        a = knowledge.record_extracted(
            s,
            Fact(
                subject,
                "equipo" if predicate == "aprueba" else "proceso",
                predicate,
                obj,
                "procedimiento" if predicate == "aprueba" else "valor",
                quote,
            ),
            chunk,
            version,
        )
        s.commit()
        return a.id


def test_new_version_keeps_facts_whose_quote_is_unchanged(app, client, ai):
    ws, doc_id = setup(app, client, ai)
    kept = _record(
        app,
        ws,
        "Comité de Riesgos Tecnológicos",
        "aprueba",
        "excepciones",
        "Las excepciones las aprueba el Comité de Riesgos Tecnológicos",
    )
    with store(app, ws).session() as s:  # a fact whose quote changes in v2
        version = s.scalars(select(DocumentVersion)).first()
        chunk = next(
            c
            for c in s.scalars(select(Chunk).where(Chunk.version_id == version.id))
            if "cinco" in c.text
        )
        team = knowledge.get_or_create_entity(
            s, "equipo", "Comité de Riesgos Tecnológicos", "manual"
        )
        proc = knowledge.get_or_create_entity(s, "proceso", "atención de solicitudes", "manual")
        a = Assertion(
            subject_id=team.id,
            predicate="responsable_de",
            object_entity_id=proc.id,
            object_key=f"e:{proc.id}",
            origin="extracted",
            review_status="verified",
        )
        s.add(a)
        s.flush()
        from nexo.storage.workspace_models import Evidence

        s.add(
            Evidence(
                assertion_id=a.id,
                document_id=version.document_id,
                version_id=version.id,
                chunk_id=chunk.id,
                quote="Las solicitudes se atienden en cinco días",
            )
        )
        s.commit()
        changed = a.id
    new_version(client, ws, doc_id, V2)
    run_worker(app)
    with store(app, ws).session() as s:
        new_v = s.scalars(select(DocumentVersion).order_by(DocumentVersion.id.desc())).first()
        kept_a = s.get(Assertion, kept)
        assert kept_a.review_status == "pending"
        assert new_v.id in {e.version_id for e in kept_a.evidence}
        assert s.get(Assertion, changed).review_status == "obsolete"


def test_history_flags_sources_that_were_superseded(app, client, ai):
    ws, doc_id = setup(app, client, ai)

    def cite(messages):
        alias = re.search(r"\[(F\d+)\]", messages[-1]["content"]).group(1)
        return {
            "afirmaciones": [{"texto": "Aplica a las aplicaciones internas.", "citas": [alias]}],
            "no_encontrado": [],
        }

    ai.llm.reply = cite
    resp = client.post(f"/w/{ws}/asistente/preguntar", data={"question": "¿A qué aplica la norma?"})
    url = resp.headers["Location"]
    assert "Fuente sustituida" not in client.get(url).get_data(as_text=True)
    new_version(client, ws, doc_id, V2)
    run_worker(app)
    assert "Fuente sustituida" in client.get(url).get_data(as_text=True)
