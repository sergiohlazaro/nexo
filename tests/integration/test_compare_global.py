"""Document comparison (5.9) and cross-workspace search (5.10)."""

import io
import json
import re

from sqlalchemy import select

from conftest import PASSWORD, add_user, create_workspace, login, run_worker, upload
from nexo.storage.global_models import AuditEvent
from nexo.storage.workspace_models import DocumentVersion

V1 = (
    "# Norma sintética\n\n"
    "## Alcance\n\nAplica a todas las aplicaciones internas.\n\n"
    "## Aprobación\n\nLa aprueba el responsable directo.\n\n"
    "## Anexo\n\nTabla de contactos antigua.\n"
).encode()
V2 = (
    "# Norma sintética\n\n"
    "## Alcance\n\nAplica a todas las aplicaciones internas.\n\n"
    "## Aprobación\n\nLa aprueba la Oficina de Accesos.\n\n"
    "## Revisión periódica\n\nSe revisa cada trimestre.\n"
).encode()


def versions(app, ws):
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        return [v.id for v in s.scalars(select(DocumentVersion).order_by(DocumentVersion.id))]


def test_compare_two_versions_by_section(app, client):
    ws = create_workspace(client)
    upload(client, ws, "norma.md", V1)
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(DocumentVersion.document_id))
    client.post(
        f"/w/{ws}/documentos/{doc_id}/version",
        data={"file": (io.BytesIO(V2), "norma_v2.md"), "version_label": "v2"},
        content_type="multipart/form-data",
    )
    run_worker(app)
    a, b = versions(app, ws)
    html = client.get(f"/w/{ws}/documentos/comparar?a={a}&b={b}").get_data(as_text=True)
    assert re.search(r"diff--added[^>]*>.*Revisión periódica", html, re.S)
    assert re.search(r"diff--removed[^>]*>.*Anexo", html, re.S)
    assert "La aprueba el responsable directo." in html
    assert "La aprueba la Oficina de Accesos." in html
    assert "1 apartado añadido" in html and "1 eliminado" in html and "1 modificado" in html
    assert "1 sin cambios" in html
    detail = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    assert f"/documentos/comparar?a={a}&amp;b={b}" in detail  # link from the history


def test_compare_two_documents_and_reject_foreign_versions(app, client):
    ws = create_workspace(client)
    upload(client, ws, "a.md", V1)
    upload(client, ws, "b.md", V2)
    run_worker(app)
    a, b = versions(app, ws)
    assert client.get(f"/w/{ws}/documentos/comparar?a={a}&b={b}").status_code == 200
    other = create_workspace(client, "Otro")
    assert client.get(f"/w/{other}/documentos/comparar?a={a}&b={b}").status_code == 404
    assert client.get(f"/w/{ws}/documentos/comparar?a={a}&b=x").status_code == 404
    page = client.get(f"/w/{ws}/documentos/comparar").get_data(as_text=True)
    assert "Elige dos documentos" in page


# --- Cross-workspace search ---------------------------------------------------------------


def test_global_search_only_in_selected_workspaces_and_audited(app, client):
    ws_a = create_workspace(client, "Cliente A")
    ws_b = create_workspace(client, "Cliente B")
    upload(client, ws_a, "a.md", b"# A\n\nEl codigo PALINDROMO-7 se usa en A.\n")
    upload(client, ws_b, "b.md", b"# B\n\nEl codigo PALINDROMO-7 se usa en B.\n")
    run_worker(app)
    client.get(f"/w/{ws_a}/documentos")  # consume the upload flash messages

    page = client.get("/buscar-global?q=palindromo").get_data(as_text=True)
    assert "Marca al menos un espacio" in page
    assert "a.md" not in page and "b.md" not in page

    only_a = client.get(f"/buscar-global?q=palindromo&espacio={ws_a}").get_data(as_text=True)
    assert "a.md" in only_a and "b.md" not in only_a
    assert "Cliente A" in only_a

    both = client.get(
        "/buscar-global", query_string={"q": "palindromo", "espacio": [ws_a, ws_b]}
    ).get_data(as_text=True)
    assert "a.md" in both and "b.md" in both
    assert f'href="/w/{ws_b}/documentos/' in both

    with app.extensions["nexo"].global_store.session() as s:
        events = s.scalars(select(AuditEvent).where(AuditEvent.action == "cross_search")).all()
    assert len(events) == 2
    assert all("palindromo" not in e.detail_json.lower() for e in events)
    assert json.loads(events[-1].detail_json)["workspaces"] == 2


def test_global_search_refuses_workspaces_of_other_users(app, client):
    ws_a = create_workspace(client, "Cliente A")
    add_user(app, "berta", PASSWORD)
    other = app.test_client()
    login(other, "berta")
    resp = other.get(f"/buscar-global?q=algo&espacio={ws_a}")
    assert resp.status_code == 404


def test_edited_paragraphs_show_word_level_changes(app, client):
    from nexo.services.compare import word_diff

    assert word_diff("Se concede en dos días.", "Se concede en tres días.") == [
        ("=", "Se concede en "),
        ("-", "dos"),
        ("+", "tres"),
        ("=", " días."),
    ]
    text = (
        "# Norma\n\n## Plazos\n\nEl acceso se concede en {} dias laborables desde la aprobacion.\n"
    )
    old, new = text.format("dos").encode(), text.format("tres").encode()
    ws = create_workspace(client)
    upload(client, ws, "norma.md", old)
    run_worker(app)
    with app.extensions["nexo"].workspace_store.open(ws).session() as s:
        doc_id = s.scalar(select(DocumentVersion.document_id))
    client.post(
        f"/w/{ws}/documentos/{doc_id}/version",
        data={"file": (io.BytesIO(new), "norma_v2.md")},
        content_type="multipart/form-data",
    )
    run_worker(app)
    a, b = versions(app, ws)
    html = client.get(f"/w/{ws}/documentos/comparar?a={a}&b={b}").get_data(as_text=True)
    assert "diff__line--edit" in html
    assert '<del class="diff__word diff__word--del">dos</del>' in html
    assert '<ins class="diff__word diff__word--add">tres</ins>' in html
