"""Skills (Phase 6): criteria 6.1–6.7 with a scripted fake model."""

import csv
import io
import re

from sqlalchemy import select

from conftest import create_workspace, run_worker, upload
from nexo.storage.workspace_models import Assertion, Document, DocumentVersion, Entity, SkillRun

DOC = (
    "# Norma sintética de accesos\n\n"
    "## Solicitud\n\nEl empleado abre un ticket en GESTORIX.\n\n"
    "## Aprobación\n\nLa solicitud la aprueba la Oficina de Accesos.\n\n"
    "## Glosario\n\nGESTORIX es la herramienta corporativa de tickets.\n"
).encode()
V2 = (
    "# Norma sintética de accesos\n\n"
    "## Solicitud\n\nEl empleado abre un ticket en GESTORIX.\n\n"
    "## Aprobación\n\nLa solicitud la aprueba el responsable directo.\n\n"
    "## Revisión\n\nLos accesos se revisan cada trimestre.\n"
).encode()


def setup(app, client):
    ws = create_workspace(client)
    upload(client, ws, "norma.md", DOC)
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(Document.id))
    return ws, doc_id


def runs(app, ws):
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        return [(r.skill, r.status) for r in s.scalars(select(SkillRun).order_by(SkillRun.id))]


def follow(client, resp):
    assert resp.status_code == 302, resp.data
    return client.get(resp.headers["Location"]).get_data(as_text=True)


def add_facts(app, ws, pending=False):
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:

        def ent(t, n):
            e = Entity(type=t, name=n, normalized_name=n.lower())
            s.add(e)
            s.flush()
            return e

        proc = ent("procedimiento", "alta de accesos")
        office = ent("equipo", "Oficina de Accesos")
        team = ent("equipo", "Identidades")
        boss = ent("persona", "Ana Ruiz")
        for subj, pred, status in (
            (office, "aprueba", "verified"),
            (team, "responsable_de", "verified"),
            (boss, "participa_en", "pending"),
        ):
            s.add(
                Assertion(
                    subject_id=subj.id,
                    predicate=pred,
                    object_entity_id=proc.id,
                    object_key=f"e:{proc.id}",
                    origin="extracted",
                    review_status=status,
                )
            )
        s.commit()
        return proc.id


# --- Catalogue and log (6.1) ---------------------------------------------------------------


def test_catalogue_lists_skills_and_runs_are_logged(app, client, ai):
    ws, _ = setup(app, client)
    page = client.get(f"/w/{ws}/habilidades").get_data(as_text=True)
    for name in (
        "Matriz RACI",
        "Resumen de documento",
        "Glosario",
        "Cambios entre versiones",
        "Exportar",
    ):
        assert name in page
    add_facts(app, ws)
    client.get(f"/w/{ws}/habilidades/raci")
    assert runs(app, ws) == [("raci", "ok")]
    assert "raci" in client.get(f"/w/{ws}/habilidades").get_data(as_text=True)


# --- RACI (6.2) -------------------------------------------------------------------------------


def test_raci_matrix_from_verified_facts_and_csv(app, client, ai):
    ws, _ = setup(app, client)
    add_facts(app, ws)
    html = client.get(f"/w/{ws}/habilidades/raci").get_data(as_text=True)
    assert "alta de accesos" in html
    assert "Oficina de Accesos" in html and "Identidades" in html
    assert "Ana Ruiz" not in html  # pending facts excluded by default
    with_pending = client.get(f"/w/{ws}/habilidades/raci?pendientes=1").get_data(as_text=True)
    assert "Ana Ruiz" in with_pending

    resp = client.get(f"/w/{ws}/habilidades/raci.csv")
    assert resp.mimetype == "text/csv"
    assert "attachment" in resp.headers["Content-Disposition"]
    text = resp.get_data(as_text=True)
    assert text.startswith("\ufeff")  # BOM so spreadsheet apps read UTF-8 correctly
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    header, row = rows[0], rows[1]
    assert header[0] == "Actividad"
    cells = dict(zip(header, row, strict=True))
    assert cells["Oficina de Accesos"] == "A" and cells["Identidades"] == "R"


def test_csv_neutralizes_formula_injection(app, client, ai):
    ws, _ = setup(app, client)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        proc = Entity(type="proceso", name='=HYPERLINK("http://malo")', normalized_name="x")
        team = Entity(type="equipo", name="@SUM(1)", normalized_name="y")
        s.add_all([proc, team])
        s.flush()
        s.add(
            Assertion(
                subject_id=team.id,
                predicate="responsable_de",
                object_entity_id=proc.id,
                object_key=f"e:{proc.id}",
                origin="manual",
                review_status="verified",
            )
        )
        s.commit()
    text = client.get(f"/w/{ws}/habilidades/raci.csv").get_data(as_text=True)
    assert "'=HYPERLINK" in text and "'@SUM" in text


# --- Export (6.3) ------------------------------------------------------------------------------


def test_export_guide_entity_and_conversation_as_markdown(app, client, ai):
    ws, _ = setup(app, client)
    proc_id = add_facts(app, ws)
    client.post(f"/w/{ws}/guias/{proc_id}/paso", data={"text": "Revisar el ticket"})
    resp = client.get(f"/w/{ws}/exportar/guia/{proc_id}")
    assert resp.mimetype == "text/markdown"
    body = resp.get_data(as_text=True)
    assert body.startswith("# ") and "Revisar el ticket" in body and "Oficina de Accesos" in body
    assert "](http" not in body  # no external links
    assert client.get(f"/w/{ws}/exportar/entidad/{proc_id}").status_code == 200
    ai.llm.reply = {"afirmaciones": [], "no_encontrado": ["x"]}
    r = client.post(f"/w/{ws}/asistente/preguntar", data={"question": "¿Qué es GESTORIX?"})
    conv = int(re.search(r"/asistente/(\d+)", r.headers["Location"]).group(1))
    conv_md = client.get(f"/w/{ws}/exportar/conversacion/{conv}").get_data(as_text=True)
    assert "¿Qué es GESTORIX?" in conv_md
    assert client.get(f"/w/{ws}/exportar/guia/99999").status_code == 404
    assert ("export", "ok") in runs(app, ws)


# --- AI skills (6.4, 6.5, 6.6, 6.7) ---------------------------------------------------------------


def test_document_summary_with_validated_citations(app, client, ai):
    ws, doc_id = setup(app, client)
    ai.llm.reply = {
        "afirmaciones": [
            {"texto": "El acceso se pide con un ticket en GESTORIX.", "citas": ["F1"]},
            {"texto": "Lo aprueba el director general.", "citas": ["F42"]},
        ],
        "no_encontrado": [],
    }
    html = follow(client, client.post(f"/w/{ws}/habilidades/resumen", data={"document_id": doc_id}))
    assert "El acceso se pide con un ticket en GESTORIX." in html
    assert "Sin respaldo" in html and "director general" in html
    assert runs(app, ws)[-1] == ("summary", "ok")


def test_glossary_keeps_only_grounded_terms(app, client, ai):
    ws, doc_id = setup(app, client)
    ai.llm.reply = {
        "terminos": [
            {
                "termino": "GESTORIX",
                "definicion": "Herramienta corporativa de tickets.",
                "cita": "GESTORIX es la herramienta corporativa de tickets",
            },
            {
                "termino": "SIEM",
                "definicion": "Sistema de monitorización.",
                "cita": "el SIEM vigila",
            },
        ]
    }
    html = follow(
        client, client.post(f"/w/{ws}/habilidades/glosario", data={"document_id": doc_id})
    )
    assert "GESTORIX" in html and "Herramienta corporativa de tickets." in html
    assert "Sistema de monitorización" not in html
    assert "1 término descartado" in html


def test_version_changes_summary_refers_to_real_sections(app, client, ai):
    ws, doc_id = setup(app, client)
    client.post(
        f"/w/{ws}/documentos/{doc_id}/version",
        data={"file": (io.BytesIO(V2), "norma_v2.md")},
        content_type="multipart/form-data",
    )
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        a, b = (v.id for v in s.scalars(select(DocumentVersion).order_by(DocumentVersion.id)))

    def reply(messages):
        content = messages[-1]["content"]
        changed = re.search(r"\[(S\d+)\][^\n]*Aprobación", content).group(1)
        return {
            "cambios": [
                {"texto": "La aprobación pasa al responsable directo.", "apartados": [changed]},
                {"texto": "Se elimina el anexo de sanciones.", "apartados": ["S99"]},
            ]
        }

    ai.llm.reply = reply
    html = follow(client, client.post(f"/w/{ws}/habilidades/cambios", data={"a": a, "b": b}))
    assert "La aprobación pasa al responsable directo." in html
    assert "anexo de sanciones" not in html.split("Sin respaldo")[0]
    assert "Interpretación generada por IA" in html


def test_ai_skills_without_ai_report_it(app, client, ai):
    ws, doc_id = setup(app, client)
    ai.llm.available = False
    html = follow(client, client.post(f"/w/{ws}/habilidades/resumen", data={"document_id": doc_id}))
    assert "IA no disponible" in html
    assert runs(app, ws)[-1] == ("summary", "ai_unavailable")
    add_facts(app, ws)
    assert client.get(f"/w/{ws}/habilidades/raci").status_code == 200  # deterministic still works


def test_skill_run_of_other_workspace_is_404(app, client, ai):
    ws, doc_id = setup(app, client)
    ai.llm.reply = {"afirmaciones": [{"texto": "Algo.", "citas": ["F1"]}], "no_encontrado": []}
    resp = client.post(f"/w/{ws}/habilidades/resumen", data={"document_id": doc_id})
    run_url = resp.headers["Location"]
    other = create_workspace(client, "Otro")
    assert client.get(run_url.replace(ws, other)).status_code == 404


def long_document(sections: int = 24) -> bytes:
    body = "".join(
        f"## Apartado {n}\n\n"
        + f"El procedimiento {n} lo coordina el equipo número {n} de la organización. " * 12
        + "\n\n"
        for n in range(1, sections + 1)
    )
    return (
        "# Manual sintético largo\n\n" + body + "## Anexo final\n\nZAFIRO es el código "
        "del sistema de archivo histórico.\n"
    ).encode()


def setup_long(app, client):
    ws = create_workspace(client)
    upload(client, ws, "manual.md", long_document())
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(Document.id))
    return ws, doc_id


def test_long_document_summary_reads_every_part_in_the_background(app, client, ai):
    ws, doc_id = setup_long(app, client)

    def reply(messages):
        content = messages[-1]["content"]
        if "AFIRMACIONES PARCIALES" in content:
            ids = re.findall(r"\[(P\d+)\]", content)
            return {
                "afirmaciones": [
                    {
                        "texto": "El manual reparte los procedimientos por equipos.",
                        "citas": ids[:2],
                    },
                    {"texto": "Incluye un anexo inventado.", "citas": ["P999"]},
                ],
                "no_encontrado": [],
            }
        first = re.search(r"\[(F\d+)\]", content).group(1)
        return {
            "afirmaciones": [{"texto": "Parte resumida.", "citas": [first]}],
            "no_encontrado": [],
        }

    ai.llm.reply = reply
    resp = client.post(f"/w/{ws}/habilidades/resumen", data={"document_id": doc_id})
    pending = follow(client, resp)
    assert "En cola" in pending and ("summary", "pending") in runs(app, ws)
    assert run_worker(app) == 1
    html = client.get(resp.headers["Location"]).get_data(as_text=True)
    assert "El manual reparte los procedimientos por equipos." in html
    assert "Sin respaldo" in html and "anexo inventado" in html
    assert re.search(r"leído entero en \d+ partes", html)
    parts = len(ai.llm.calls) - 1
    assert parts >= 2  # one call per part plus the combining call
    assert runs(app, ws)[-1] == ("summary", "ok")


def test_long_document_glossary_includes_terms_from_the_last_part(app, client, ai):
    ws, doc_id = setup_long(app, client)

    def reply(messages):
        if "ZAFIRO" in messages[-1]["content"]:
            return {
                "terminos": [
                    {
                        "termino": "ZAFIRO",
                        "definicion": "Sistema de archivo histórico.",
                        "cita": "ZAFIRO es el código del sistema de archivo histórico.",
                    }
                ]
            }
        return {"terminos": []}

    ai.llm.reply = reply
    resp = client.post(f"/w/{ws}/habilidades/glosario", data={"document_id": doc_id})
    assert resp.status_code == 302
    run_worker(app)
    html = client.get(resp.headers["Location"]).get_data(as_text=True)
    assert "ZAFIRO" in html and "Sistema de archivo histórico." in html
