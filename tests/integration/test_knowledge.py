"""Knowledge base (Phase 4) with a scripted fake model: criteria 4.1–4.13."""

import re

from sqlalchemy import select

from conftest import create_workspace, run_worker, upload
from nexo.knowledge import service
from nexo.knowledge.extraction import validate_fact
from nexo.storage.workspace_models import Assertion, Conflict, DocumentVersion, Entity, Evidence

POLICY = (
    "# Política sintética de excepciones\n\n"
    "## Aprobación\n\n"
    "Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos.\n\n"
    "## Responsables\n\n"
    "Marta Ibáñez es la Directora de Seguridad y pertenece al equipo de Seguridad de la "
    "Información. El proceso de gestión de excepciones no tiene responsable asignado.\n"
).encode()
OTHER = (
    "# Norma sintética de riesgos\n\n"
    "## Aprobación\n\n"
    "Las excepciones de seguridad las aprueba la Oficina de Riesgos.\n"
).encode()

FACTS = {
    "aprueba el Comité": [
        {
            "sujeto": "Comité de Riesgos Tecnológicos",
            "tipo_sujeto": "equipo",
            "relacion": "aprueba",
            "objeto": "excepciones de seguridad",
            "tipo_objeto": "procedimiento",
            "cita": "Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos",
        },
        {  # invented name: not in the fragment
            "sujeto": "Mallory Sanz",
            "tipo_sujeto": "persona",
            "relacion": "aprueba",
            "objeto": "excepciones de seguridad",
            "tipo_objeto": "procedimiento",
            "cita": "Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos",
        },
    ],
    "Marta Ibáñez": [
        {
            "sujeto": "Marta Ibáñez",
            "tipo_sujeto": "persona",
            "relacion": "cargo",
            "objeto": "Directora de Seguridad",
            "tipo_objeto": "valor",
            "cita": "Marta Ibáñez es la Directora de Seguridad",
        },
        {
            "sujeto": "Marta Ibáñez",
            "tipo_sujeto": "persona",
            "relacion": "pertenece_a",
            "objeto": "Seguridad de la Información",
            "tipo_objeto": "equipo",
            "cita": (
                "Marta Ibáñez es la Directora de Seguridad y pertenece al equipo de "
                "Seguridad de la Información"
            ),
        },
        {  # predicate outside the vocabulary
            "sujeto": "Marta Ibáñez",
            "tipo_sujeto": "persona",
            "relacion": "admira_a",
            "objeto": "Seguridad de la Información",
            "tipo_objeto": "equipo",
            "cita": "Marta Ibáñez es la Directora de Seguridad",
        },
        {  # quote not in the fragment
            "sujeto": "Marta Ibáñez",
            "tipo_sujeto": "persona",
            "relacion": "contacto",
            "objeto": "marta@ejemplo.test",
            "tipo_objeto": "valor",
            "cita": "su correo es marta@ejemplo.test",
        },
        {
            "sujeto": "gestión de excepciones",
            "tipo_sujeto": "proceso",
            "relacion": "participa_en",  # wrong subject type for the predicate
            "objeto": "Seguridad de la Información",
            "tipo_objeto": "equipo",
            "cita": "El proceso de gestión de excepciones no tiene responsable asignado",
        },
    ],
    "la Oficina de Riesgos": [
        {
            "sujeto": "Oficina de Riesgos",
            "tipo_sujeto": "equipo",
            "relacion": "aprueba",
            "objeto": "excepciones de seguridad",
            "tipo_objeto": "procedimiento",
            "cita": "Las excepciones de seguridad las aprueba la Oficina de Riesgos",
        }
    ],
}


def fake_extractor(messages):
    fragment = re.search(r"<<<\n(.*?)\n>>>", messages[-1]["content"], re.S).group(1)
    facts = []
    for marker, items in FACTS.items():
        if marker in fragment:
            facts.extend(items)
    return {"hechos": facts}


def setup(app, client, ai, *docs):
    ai.llm.reply = fake_extractor
    ws = create_workspace(client)
    for name, data in docs or [("politica.md", POLICY)]:
        upload(client, ws, name, data)
    run_worker(app)
    return ws


def handle(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def doc_id(app, ws, title):
    with handle(app, ws).session() as s:
        return s.scalar(
            select(DocumentVersion.document_id).where(DocumentVersion.original_filename == title)
        )


def extract(client, ws, document_id):
    return client.post(f"/w/{ws}/documentos/{document_id}/extraer")


def assertions(app, ws):
    with handle(app, ws).session() as s:
        return [
            (
                a.subject.name,
                a.predicate,
                a.object_entity.name if a.object_entity else a.object_value,
                a.review_status,
                a.origin,
            )
            for a in s.scalars(select(Assertion).order_by(Assertion.id))
        ]


# --- Deterministic validation (4.2, 4.3) ---------------------------------------------


def test_validate_fact_requires_names_and_quote_in_fragment():
    text = "Las excepciones de seguridad las aprueba el Comité de Riesgos Tecnológicos."
    good = FACTS["aprueba el Comité"][0]
    assert validate_fact(good, text) is not None
    assert validate_fact(FACTS["aprueba el Comité"][1], text) is None  # invented name
    assert validate_fact({**good, "cita": "algo que no está"}, text) is None
    assert validate_fact({**good, "relacion": "odia"}, text) is None
    assert validate_fact({**good, "tipo_objeto": "herramienta"}, text) is None
    assert validate_fact({**good, "tipo_sujeto": "planeta"}, text) is None
    # accents, case and spacing are normalized when comparing
    loose = {**good, "sujeto": "comite de  riesgos tecnologicos"}
    assert validate_fact(loose, text) is not None
    # the quote itself must mention at least one end of the fact
    text2 = text + " La Oficina de Riesgos revisa los informes trimestrales."
    weak = {**good, "sujeto": "Oficina de Riesgos", "cita": "revisa los informes trimestrales"}
    assert validate_fact(weak, text2) is None
    # leading articles are removed from names
    article = validate_fact({**good, "sujeto": "el Comité de Riesgos Tecnológicos"}, text)
    assert article is not None and article.subject == "Comité de Riesgos Tecnológicos"


# --- Extraction job (4.1, 4.4, 4.5, 4.12) ----------------------------------------------


def test_extraction_creates_pending_facts_with_evidence(app, client, ai):
    ws = setup(app, client, ai)
    resp = extract(client, ws, doc_id(app, ws, "politica.md"))
    assert resp.status_code == 302
    run_worker(app)
    facts = assertions(app, ws)
    assert (
        "Comité de Riesgos Tecnológicos",
        "aprueba",
        "excepciones de seguridad",
        "pending",
        "extracted",
    ) in facts
    assert ("Marta Ibáñez", "cargo", "Directora de Seguridad", "pending", "extracted") in facts
    assert (
        "Marta Ibáñez",
        "pertenece_a",
        "Seguridad de la Información",
        "pending",
        "extracted",
    ) in facts
    assert len(facts) == 3  # invented name, unknown predicate, bad quote, bad type: discarded
    assert not any("Mallory" in f[0] for f in facts)
    with handle(app, ws).session() as s:
        for ev in s.scalars(select(Evidence)):
            chunk_text = s.execute(
                select(DocumentVersion).where(DocumentVersion.id == ev.version_id)
            ).scalar_one()
            assert chunk_text  # evidence points to a real version
            assert ev.quote and ev.chunk_id
        version = s.scalars(select(DocumentVersion)).one()
        assert "descartad" in version.status_detail  # summary of discarded proposals


def test_reextraction_is_idempotent_and_respects_rejections(app, client, ai):
    ws = setup(app, client, ai)
    did = doc_id(app, ws, "politica.md")
    extract(client, ws, did)
    run_worker(app)
    with handle(app, ws).session() as s:
        cargo = s.scalars(select(Assertion).where(Assertion.predicate == "cargo")).one()
        counts = (
            len(s.scalars(select(Entity)).all()),
            len(s.scalars(select(Assertion)).all()),
            len(s.scalars(select(Evidence)).all()),
        )
    assert client.post(f"/w/{ws}/conocimiento/afirmacion/{cargo.id}/rechazar").status_code == 302
    extract(client, ws, did)
    run_worker(app)
    with handle(app, ws).session() as s:
        assert (
            len(s.scalars(select(Entity)).all()),
            len(s.scalars(select(Assertion)).all()),
            len(s.scalars(select(Evidence)).all()),
        ) == counts
        assert s.get(Assertion, cargo.id).review_status == "rejected"


def test_only_the_user_verifies(app, client, ai):
    ws = setup(app, client, ai)
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    with handle(app, ws).session() as s:
        a = s.scalars(select(Assertion).where(Assertion.predicate == "aprueba")).one()
    assert client.post(f"/w/{ws}/conocimiento/afirmacion/{a.id}/verificar").status_code == 302
    with handle(app, ws).session() as s:
        assert s.get(Assertion, a.id).review_status == "verified"


def test_without_ai_extraction_waits_without_spending_attempts(app, client, ai):
    ws = setup(app, client, ai)
    ai.llm.available = False
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    from nexo.storage.workspace_models import Job

    with handle(app, ws).session() as s:
        job = s.scalars(select(Job).where(Job.kind == "extract_knowledge")).one()
        assert job.status == "pending"
        assert job.attempts == 0
        assert s.scalars(select(Assertion)).all() == []


# --- Conflicts, obsolescence, gaps (4.8, 4.9, 4.10) ------------------------------------


def test_contradicting_documents_create_a_conflict_to_resolve(app, client, ai):
    ws = setup(app, client, ai, ("politica.md", POLICY), ("norma.md", OTHER))
    extract(client, ws, doc_id(app, ws, "politica.md"))
    extract(client, ws, doc_id(app, ws, "norma.md"))
    run_worker(app)
    with handle(app, ws).session() as s:
        conflict = s.scalars(select(Conflict)).one()
        assert conflict.status == "open"
        names = {conflict.assertion_a.subject.name, conflict.assertion_b.subject.name}
    assert names == {"Comité de Riesgos Tecnológicos", "Oficina de Riesgos"}
    page = client.get(f"/w/{ws}/conocimiento/pendientes").get_data(as_text=True)
    assert "Posible contradicción" in page
    resp = client.post(
        f"/w/{ws}/conocimiento/conflicto/{conflict.id}/resolver", data={"decision": "a"}
    )
    assert resp.status_code == 302
    with handle(app, ws).session() as s:
        c = s.get(Conflict, conflict.id)
        assert c.status == "resolved"
        assert c.assertion_a.review_status == "verified"
        assert c.assertion_b.review_status == "rejected"


def test_deleting_the_only_source_makes_facts_obsolete(app, client, ai):
    ws = setup(app, client, ai, ("politica.md", POLICY), ("norma.md", OTHER))
    pid, nid = doc_id(app, ws, "politica.md"), doc_id(app, ws, "norma.md")
    extract(client, ws, pid)
    extract(client, ws, nid)
    run_worker(app)
    client.post(f"/w/{ws}/documentos/{nid}/eliminar")
    with handle(app, ws).session() as s:
        by_subject = {a.subject.name: a.review_status for a in s.scalars(select(Assertion))}
    assert by_subject["Oficina de Riesgos"] == "obsolete"
    assert by_subject["Comité de Riesgos Tecnológicos"] == "pending"
    page = client.get(f"/w/{ws}/conocimiento/pendientes?vista=obsoletas").get_data(as_text=True)
    assert "Oficina de Riesgos" in page


def test_gaps_are_listed(app, client, ai):
    ws = setup(app, client, ai)
    with handle(app, ws).session() as s:
        service.create_entity(s, "proceso", "Gestión de proveedores")
        service.create_entity(s, "persona", "Persona Sin Equipo")
        service.create_entity(s, "herramienta", "GESTORIX")
        s.commit()
    page = client.get(f"/w/{ws}/conocimiento/pendientes?vista=lagunas").get_data(as_text=True)
    assert "Gestión de proveedores" in page
    assert "Procesos sin responsable" in page
    assert "Persona Sin Equipo" in page
    assert "GESTORIX" in page


# --- Pages, manual entries, isolation (4.6, 4.7, 4.11, 4.14) ---------------------------


def test_same_name_with_another_compatible_type_reuses_the_entity(app, client, ai):
    ws = setup(app, client, ai)
    with handle(app, ws).session() as s:
        team = service.create_entity(s, "departamento", "Seguridad de la Información")
        s.commit()
        team_id = team.id
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    with handle(app, ws).session() as s:
        same_name = s.scalars(
            select(Entity).where(Entity.normalized_name == "seguridad de la informacion")
        ).all()
    assert [e.id for e in same_name] == [team_id]


def test_entity_pages_show_relations_both_ways(app, client, ai):
    ws = setup(app, client, ai)
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    with handle(app, ws).session() as s:
        marta = s.scalars(select(Entity).where(Entity.name == "Marta Ibáñez")).one()
        team = s.scalars(select(Entity).where(Entity.name == "Seguridad de la Información")).one()
    person_page = client.get(f"/w/{ws}/conocimiento/entidad/{marta.id}").get_data(as_text=True)
    assert "Directora de Seguridad" in person_page
    assert f'href="/w/{ws}/conocimiento/entidad/{team.id}"' in person_page
    assert "Pendiente" in person_page and "Extraído" in person_page
    assert "pertenece al equipo de Seguridad" in person_page  # evidence quote
    team_page = client.get(f"/w/{ws}/conocimiento/entidad/{team.id}").get_data(as_text=True)
    assert "Integrantes" in team_page
    assert f'href="/w/{ws}/conocimiento/entidad/{marta.id}"' in team_page


def test_manual_entity_and_relation(app, client, ai):
    ws = setup(app, client, ai)
    resp = client.post(
        f"/w/{ws}/conocimiento/entidad/nueva", data={"type": "persona", "name": "Luis Pérez"}
    )
    assert resp.status_code == 302
    luis_url = resp.headers["Location"]
    luis_id = int(re.search(r"/entidad/(\d+)", luis_url).group(1))
    resp = client.post(
        f"/w/{ws}/conocimiento/entidad/{luis_id}/relacion",
        data={"predicate": "cargo", "target": "Analista de riesgos", "target_type": "valor"},
    )
    assert resp.status_code == 302
    page = client.get(luis_url).get_data(as_text=True)
    assert "Analista de riesgos" in page
    assert "Manual" in page
    with handle(app, ws).session() as s:
        a = s.scalars(select(Assertion).where(Assertion.subject_id == luis_id)).one()
        assert (a.origin, a.review_status) == ("manual", "verified")
    bad = client.post(
        f"/w/{ws}/conocimiento/entidad/{luis_id}/relacion",
        data={"predicate": "gestiona", "target": "Analista", "target_type": "persona"},
    )
    assert bad.status_code == 400  # type not allowed for the predicate


def test_explorer_lists_and_filters(app, client, ai):
    ws = setup(app, client, ai)
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    html = client.get(f"/w/{ws}/conocimiento/explorador").get_data(as_text=True)
    assert "Marta Ibáñez" in html and "Comité de Riesgos Tecnológicos" in html
    people = client.get(f"/w/{ws}/conocimiento/personas").get_data(as_text=True)
    assert "Marta Ibáñez" in people and "excepciones de seguridad" not in people
    procs = client.get(f"/w/{ws}/conocimiento/procedimientos").get_data(as_text=True)
    assert "excepciones de seguridad" in procs
    filtered = client.get(f"/w/{ws}/conocimiento/explorador?q=marta").get_data(as_text=True)
    assert "Marta Ibáñez" in filtered and "Comité de Riesgos" not in filtered


def test_entities_are_isolated_per_workspace(app, client, ai):
    ws = setup(app, client, ai)
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    other = create_workspace(client, "Otro")
    with handle(app, ws).session() as s:
        marta_id = s.scalars(select(Entity).where(Entity.name == "Marta Ibáñez")).one().id
    assert client.get(f"/w/{other}/conocimiento/entidad/{marta_id}").status_code == 404
    assert "Marta" not in client.get(f"/w/{other}/conocimiento/explorador").get_data(as_text=True)


# --- Assistant uses verified knowledge (4.13) ------------------------------------------


def test_assistant_context_includes_evidence_of_verified_facts(app, client, ai):
    ws = setup(app, client, ai)
    extract(client, ws, doc_id(app, ws, "politica.md"))
    run_worker(app)
    question = "¿Qué sabes de Marta Ibáñez?"
    with handle(app, ws).session() as s:
        cargo = s.scalars(select(Assertion).where(Assertion.predicate == "cargo")).one()
        evidence_chunk = cargo.evidence[0].chunk_id
        assert service.structured_chunk_ids(s, question) == []  # pending facts are not used
    client.post(f"/w/{ws}/conocimiento/afirmacion/{cargo.id}/verificar")
    with handle(app, ws).session() as s:
        assert service.structured_chunk_ids(s, question) == [evidence_chunk]

    captured = {}

    def answer(messages):
        captured["context"] = messages[-1]["content"]
        return {"afirmaciones": [], "no_encontrado": ["x"]}

    ai.llm.reply = answer
    # The question shares no words with the fragment except the entity's name.
    client.post(f"/w/{ws}/asistente/preguntar", data={"question": "¿Qué sabes de Marta Ibáñez?"})
    assert "Directora de Seguridad" in captured["context"]


def _approval(subject: str, quote: str) -> dict:
    return {
        "sujeto": subject,
        "tipo_sujeto": "equipo",
        "relacion": "aprueba",
        "objeto": "excepciones de seguridad",
        "tipo_objeto": "procedimiento",
        "cita": quote,
    }


def _conflicts(app, ws) -> int:
    with handle(app, ws).session() as s:
        return len(s.scalars(select(Conflict)).all())


def test_cumulative_approvals_are_not_contradictions(app, client, ai, monkeypatch):
    also = (
        "# Norma sintética de riesgos\n\n## Aprobación\n\n"
        "Las excepciones de seguridad también las aprueba la Oficina de Riesgos.\n"
    ).encode()
    quote = "Las excepciones de seguridad también las aprueba la Oficina de Riesgos"
    monkeypatch.setitem(FACTS, "también las aprueba", [_approval("Oficina de Riesgos", quote)])
    ws = setup(app, client, ai, ("politica.md", POLICY), ("norma.md", also))
    extract(client, ws, doc_id(app, ws, "politica.md"))
    extract(client, ws, doc_id(app, ws, "norma.md"))
    run_worker(app)
    assert _conflicts(app, ws) == 0


def test_a_source_naming_both_approvers_is_not_a_contradiction(app, client, ai, monkeypatch):
    both = (
        "# Norma sintética de riesgos\n\n## Aprobación\n\n"
        "Las excepciones de seguridad las aprueba la Oficina de Riesgos tras el informe "
        "del Comité de Riesgos Tecnológicos.\n"
    ).encode()
    quote = "Las excepciones de seguridad las aprueba la Oficina de Riesgos tras el informe"
    monkeypatch.setitem(FACTS, "tras el informe", [_approval("Oficina de Riesgos", quote)])
    ws = setup(app, client, ai, ("politica.md", POLICY), ("norma.md", both))
    extract(client, ws, doc_id(app, ws, "politica.md"))
    extract(client, ws, doc_id(app, ws, "norma.md"))
    run_worker(app)
    assert _conflicts(app, ws) == 0


def test_approval_by_a_unit_of_the_other_is_delegation(app, client, ai, monkeypatch):
    org = (
        "# Organigrama sintético\n\n## Estructura\n\n"
        "La Oficina de Riesgos pertenece al Comité de Riesgos Tecnológicos.\n"
    ).encode()
    monkeypatch.setitem(
        FACTS,
        "pertenece al Comité",
        [
            {
                "sujeto": "Oficina de Riesgos",
                "tipo_sujeto": "equipo",
                "relacion": "pertenece_a",
                "objeto": "Comité de Riesgos Tecnológicos",
                "tipo_objeto": "equipo",
                "cita": "La Oficina de Riesgos pertenece al Comité de Riesgos Tecnológicos",
            }
        ],
    )
    ws = setup(
        app, client, ai, ("organigrama.md", org), ("politica.md", POLICY), ("norma.md", OTHER)
    )
    for name in ("organigrama.md", "politica.md", "norma.md"):
        extract(client, ws, doc_id(app, ws, name))
        run_worker(app)
    assert _conflicts(app, ws) == 0


def test_the_section_heading_can_name_the_subject():
    text = "Ejecuta las pruebas técnicas y gestiona la herramienta QUILLBERRY."
    fact = {
        "sujeto": "Seguridad de Aplicaciones",
        "tipo_sujeto": "equipo",
        "relacion": "gestiona",
        "objeto": "QUILLBERRY",
        "tipo_objeto": "herramienta",
        "cita": "gestiona la herramienta QUILLBERRY",
    }
    assert validate_fact(fact, text) is None  # the name is nowhere
    assert validate_fact(fact, text, "Seguridad de Aplicaciones") is not None
    heading_quote = dict(fact, cita="Seguridad de Aplicaciones gestiona QUILLBERRY")
    assert validate_fact(heading_quote, text, "Seguridad de Aplicaciones") is None  # not literal
