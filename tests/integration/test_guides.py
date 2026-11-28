"""Procedure guides (Phase 5): criteria 5.6–5.8 with a scripted fake model."""

from sqlalchemy import select

from conftest import create_workspace, run_worker, upload
from nexo.storage.workspace_models import Assertion, Document, Entity, ProcedureStep

DOC = (
    "# Procedimiento sintético de alta de accesos\n\n"
    "## Pasos\n\n"
    "Primero, el empleado abre un ticket en GESTORIX indicando la aplicación.\n\n"
    "Después, el responsable directo aprueba la solicitud en el propio ticket.\n\n"
    "Por último, Administración de Identidades concede el acceso en dos días.\n"
).encode()

STEPS = {
    "pasos": [
        {"texto": "Abrir un ticket en GESTORIX", "cita": "el empleado abre un ticket en GESTORIX"},
        {
            "texto": "El responsable directo aprueba",
            "cita": "el responsable directo aprueba la solicitud",
        },
        {
            "texto": "Llamar al director general",
            "cita": "se llama al director general por teléfono",
        },
        {"texto": "Conceder el acceso", "cita": "Administración de Identidades concede el acceso"},
    ]
}


def setup(app, client, ai):
    ws = create_workspace(client)
    upload(client, ws, "alta.md", DOC)
    run_worker(app)
    store = app.extensions["nexo"].workspace_store.open(ws)
    with store.session() as s:
        proc = Entity(
            type="procedimiento", name="alta de accesos", normalized_name="alta de accesos"
        )
        team = Entity(
            type="equipo",
            name="Administración de Identidades",
            normalized_name="administracion de identidades",
        )
        tool = Entity(type="herramienta", name="GESTORIX", normalized_name="gestorix")
        s.add_all([proc, team, tool])
        s.flush()
        s.add_all(
            [
                Assertion(
                    subject_id=team.id,
                    predicate="responsable_de",
                    object_entity_id=proc.id,
                    object_key=f"e:{proc.id}",
                    origin="manual",
                    review_status="verified",
                ),
                Assertion(
                    subject_id=proc.id,
                    predicate="usa",
                    object_entity_id=tool.id,
                    object_key=f"e:{tool.id}",
                    origin="manual",
                    review_status="verified",
                ),
            ]
        )
        s.commit()
        ids = proc.id, s.scalar(select(Document.id))
    ai.llm.reply = STEPS
    return ws, store, *ids


def steps(store):
    with store.session() as s:
        return [
            (st.text, st.origin, st.review_status)
            for st in s.scalars(select(ProcedureStep).order_by(ProcedureStep.ordinal))
        ]


def test_proposed_steps_are_grounded_pending_and_ordered(app, client, ai):
    ws, store, proc_id, doc_id = setup(app, client, ai)
    resp = client.post(f"/w/{ws}/guias/{proc_id}/proponer", data={"document_id": doc_id})
    assert resp.status_code == 302
    assert steps(store) == [
        ("Abrir un ticket en GESTORIX", "extracted", "pending"),
        ("El responsable directo aprueba", "extracted", "pending"),
        ("Conceder el acceso", "extracted", "pending"),
    ]  # the step with an invented quote was discarded
    with store.session() as s:
        first = s.scalars(select(ProcedureStep).order_by(ProcedureStep.ordinal)).first()
        assert first.chunk_id and first.document_id == doc_id and first.quote
    page = client.get(f"/w/{ws}/guias/{proc_id}").get_data(as_text=True)
    assert "Pendiente" in page and "Abrir un ticket en GESTORIX" in page
    assert "descartado" in page.lower() or "descartad" in page.lower()

    # proposing again does not duplicate steps
    client.post(f"/w/{ws}/guias/{proc_id}/proponer", data={"document_id": doc_id})
    assert len(steps(store)) == 3


def test_review_own_steps_and_reordering(app, client, ai):
    ws, store, proc_id, doc_id = setup(app, client, ai)
    client.post(f"/w/{ws}/guias/{proc_id}/proponer", data={"document_id": doc_id})
    with store.session() as s:
        ids = [st.id for st in s.scalars(select(ProcedureStep).order_by(ProcedureStep.ordinal))]
    client.post(f"/w/{ws}/guias/paso/{ids[0]}/verificar")
    client.post(f"/w/{ws}/guias/paso/{ids[1]}/rechazar")
    client.post(f"/w/{ws}/guias/{proc_id}/paso", data={"text": "Avisar al equipo antes de pedirlo"})
    current = steps(store)
    assert ("Abrir un ticket en GESTORIX", "extracted", "verified") in current
    assert ("Avisar al equipo antes de pedirlo", "own", "verified") in current
    page = client.get(f"/w/{ws}/guias/{proc_id}").get_data(as_text=True)
    assert "El responsable directo aprueba" not in page  # rejected steps are hidden
    assert "step--own" in page  # own steps are visually distinct

    with store.session() as s:
        own = s.scalar(select(ProcedureStep.id).where(ProcedureStep.origin == "own"))
    client.post(f"/w/{ws}/guias/paso/{own}/subir")
    client.post(f"/w/{ws}/guias/paso/{own}/subir")
    visible = [t for t, _, st in steps(store) if st != "rejected"]
    assert visible[0] == "Avisar al equipo antes de pedirlo"


def test_guide_brings_owners_tools_and_documents(app, client, ai):
    ws, _store, proc_id, doc_id = setup(app, client, ai)
    client.post(f"/w/{ws}/guias/{proc_id}/proponer", data={"document_id": doc_id})
    page = client.get(f"/w/{ws}/guias/{proc_id}").get_data(as_text=True)
    assert "Administración de Identidades" in page  # responsible (verified fact)
    assert "GESTORIX" in page  # tool used
    assert "alta.md" in page  # reference document


def test_guide_only_for_procedures_and_isolated(app, client, ai):
    ws, store, proc_id, _doc_id = setup(app, client, ai)
    with store.session() as s:
        team_id = s.scalar(select(Entity.id).where(Entity.type == "equipo"))
    assert client.get(f"/w/{ws}/guias/{team_id}").status_code == 404
    other = create_workspace(client, "Otro")
    assert client.get(f"/w/{other}/guias/{proc_id}").status_code == 404


def test_without_ai_proposing_reports_it(app, client, ai):
    ws, store, proc_id, doc_id = setup(app, client, ai)
    ai.llm.available = False
    client.post(f"/w/{ws}/guias/{proc_id}/proponer", data={"document_id": doc_id})
    page = client.get(f"/w/{ws}/guias/{proc_id}").get_data(as_text=True)
    assert "IA no disponible" in page
    assert steps(store) == []
