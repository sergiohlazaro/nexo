"""Personal memory (Phase 5): criteria 5.1–5.5 and 5.11."""

import re

from sqlalchemy import select

from conftest import create_workspace, run_worker, upload
from nexo.storage.workspace_models import Document, Entity, LearningItem, Message, PersonalNote

DOC = b"# Guia sintetica\n\n## Accesos\n\nEl acceso se solicita en GESTORIX.\n"


def setup(app, client):
    ws = create_workspace(client)
    upload(client, ws, "guia.md", DOC)
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(Document.id))
    return ws, doc_id


def session(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws).session()


# --- Notes (5.1) ----------------------------------------------------------------------


def test_notes_on_document_entity_and_free(app, client):
    ws, doc_id = setup(app, client)
    with session(app, ws) as s:
        entity = Entity(type="equipo", name="Redes", normalized_name="redes")
        s.add(entity)
        s.commit()
        entity_id = entity.id
    for kind, target in (("document", doc_id), ("entity", entity_id), ("none", "")):
        resp = client.post(
            f"/w/{ws}/notas",
            data={"text": f"Nota personal {kind}", "target_kind": kind, "target_id": target},
        )
        assert resp.status_code == 302
    doc_page = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    assert "Nota personal document" in doc_page
    assert "note--personal" in doc_page  # visually distinct
    entity_page = client.get(f"/w/{ws}/conocimiento/entidad/{entity_id}").get_data(as_text=True)
    assert "Nota personal entity" in entity_page
    listing = client.get(f"/w/{ws}/notas").get_data(as_text=True)
    assert all(f"Nota personal {k}" in listing for k in ("document", "entity", "none"))

    with session(app, ws) as s:
        note_id = s.scalar(select(PersonalNote.id).where(PersonalNote.target_kind == "none"))
    client.post(f"/w/{ws}/notas/{note_id}/editar", data={"text": "Nota editada"})
    assert "Nota editada" in client.get(f"/w/{ws}/notas").get_data(as_text=True)
    client.post(f"/w/{ws}/notas/{note_id}/eliminar")
    assert "Nota editada" not in client.get(f"/w/{ws}/notas").get_data(as_text=True)


def test_note_on_missing_target_is_rejected(app, client):
    ws, _ = setup(app, client)
    resp = client.post(
        f"/w/{ws}/notas", data={"text": "x", "target_kind": "document", "target_id": "999"}
    )
    assert resp.status_code == 404
    resp = client.post(f"/w/{ws}/notas", data={"text": "x", "target_kind": "raro"})
    assert resp.status_code == 400


def test_notes_are_never_assistant_sources(app, client, ai):
    ws, doc_id = setup(app, client)
    client.post(
        f"/w/{ws}/notas",
        data={
            "text": "Recordatorio XILOFONO privado",
            "target_kind": "document",
            "target_id": doc_id,
        },
    )
    captured = []
    ai.llm.reply = lambda messages: (
        captured.append(messages)
        or {
            "afirmaciones": [],
            "no_encontrado": ["x"],
        }
    )
    client.post(
        f"/w/{ws}/asistente/preguntar", data={"question": "¿Dónde se solicita XILOFONO acceso?"}
    )
    sent = " ".join(m["content"] for call in captured for m in call)
    assert "XILOFONO privado" not in sent


# --- Favourites (5.2) --------------------------------------------------------------------


def test_favourites_toggle_and_list(app, client, ai):
    ws, doc_id = setup(app, client)
    ai.llm.reply = {"afirmaciones": [], "no_encontrado": ["x"]}
    resp = client.post(f"/w/{ws}/asistente/preguntar", data={"question": "¿Qué es GESTORIX?"})
    conv_id = int(re.search(r"/asistente/(\d+)", resp.headers["Location"]).group(1))
    for kind, target in (("document", doc_id), ("conversation", conv_id)):
        assert (
            client.post(
                f"/w/{ws}/favoritos/alternar", data={"kind": kind, "target_id": target}
            ).status_code
            == 302
        )
    page = client.get(f"/w/{ws}/favoritos").get_data(as_text=True)
    assert "guia.md" in page and "¿Qué es GESTORIX?" in page
    assert "guia.md" in client.get(f"/w/{ws}/").get_data(as_text=True)  # dashboard
    client.post(f"/w/{ws}/favoritos/alternar", data={"kind": "document", "target_id": doc_id})
    assert "guia.md" not in client.get(f"/w/{ws}/favoritos").get_data(as_text=True)


# --- Learning items (5.3, 5.4) ---------------------------------------------------------------


def test_learning_items_lifecycle(app, client):
    ws, doc_id = setup(app, client)
    client.post(
        f"/w/{ws}/aprendizaje",
        data={
            "title": "Entender GESTORIX",
            "notes": "",
            "target_kind": "document",
            "target_id": doc_id,
        },
    )
    client.post(f"/w/{ws}/aprendizaje", data={"title": "Repasar el SGSI", "target_kind": "none"})
    page = client.get(f"/w/{ws}/aprendizaje").get_data(as_text=True)
    assert "Entender GESTORIX" in page and "Repasar el SGSI" in page
    with session(app, ws) as s:
        item_id = s.scalar(select(LearningItem.id).where(LearningItem.title == "Entender GESTORIX"))
    client.post(f"/w/{ws}/aprendizaje/{item_id}/aprendido")
    with session(app, ws) as s:
        assert s.get(LearningItem, item_id).status == "learned"


def test_learning_question_answers_only_from_registered_items(app, client, ai):
    ws, _ = setup(app, client)
    client.post(f"/w/{ws}/aprendizaje", data={"title": "Repasar el SGSI", "target_kind": "none"})
    client.post(f"/w/{ws}/aprendizaje", data={"title": "Ya sabido", "target_kind": "none"})
    with session(app, ws) as s:
        done = s.scalar(select(LearningItem.id).where(LearningItem.title == "Ya sabido"))
    client.post(f"/w/{ws}/aprendizaje/{done}/aprendido")

    resp = client.post(
        f"/w/{ws}/asistente/preguntar", data={"question": "¿Qué tengo pendiente de aprender?"}
    )
    html = client.get(resp.headers["Location"]).get_data(as_text=True)
    assert "Repasar el SGSI" in html
    assert "Ya sabido" not in html
    assert "registrado por ti" in html.lower()
    assert ai.llm.calls == []  # never generated by the model


def test_learning_question_with_nothing_registered(app, client, ai):
    ws, _ = setup(app, client)
    resp = client.post(
        f"/w/{ws}/asistente/preguntar", data={"question": "¿qué me queda por aprender?"}
    )
    html = client.get(resp.headers["Location"]).get_data(as_text=True)
    assert "No tienes pendientes de aprendizaje registrados" in html
    assert ai.llm.calls == []


# --- Unresolved questions (5.5) --------------------------------------------------------------


def test_unanswered_questions_are_listed_and_can_be_resolved(app, client, ai):
    ws, _ = setup(app, client)
    ai.llm.reply = {"afirmaciones": [], "no_encontrado": ["Presupuesto"]}
    client.post(
        f"/w/{ws}/asistente/preguntar", data={"question": "¿Cuál es el presupuesto de GESTORIX?"}
    )
    page = client.get(f"/w/{ws}/preguntas").get_data(as_text=True)
    assert "¿Cuál es el presupuesto de GESTORIX?" in page
    review = client.get(f"/w/{ws}/conocimiento/pendientes?vista=lagunas").get_data(as_text=True)
    assert "Preguntas sin respuesta" in review and "presupuesto de GESTORIX" in review
    with session(app, ws) as s:
        msg_id = s.scalar(select(Message.id).where(Message.status == "no_evidence"))
    client.post(f"/w/{ws}/preguntas/{msg_id}/resolver")
    assert "presupuesto de GESTORIX" not in client.get(f"/w/{ws}/preguntas").get_data(as_text=True)


# --- Isolation (5.11) ------------------------------------------------------------------------


def test_personal_items_are_isolated(app, client):
    ws, doc_id = setup(app, client)
    other = create_workspace(client, "Otro")
    client.post(f"/w/{ws}/notas", data={"text": "Secreto A", "target_kind": "none"})
    client.post(f"/w/{ws}/aprendizaje", data={"title": "Pendiente A", "target_kind": "none"})
    with session(app, ws) as s:
        note_id = s.scalar(select(PersonalNote.id))
    assert "Secreto A" not in client.get(f"/w/{other}/notas").get_data(as_text=True)
    assert "Pendiente A" not in client.get(f"/w/{other}/aprendizaje").get_data(as_text=True)
    assert client.post(f"/w/{other}/notas/{note_id}/eliminar").status_code == 404
    resp = client.post(
        f"/w/{other}/favoritos/alternar", data={"kind": "document", "target_id": doc_id}
    )
    assert resp.status_code == 404  # the document belongs to the other workspace
