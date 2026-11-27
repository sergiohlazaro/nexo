import io
import re
from datetime import date, timedelta

from sqlalchemy import select

from conftest import build_pdf, create_workspace, run_worker, upload
from nexo.storage.workspace_models import Chunk, Document, DocumentVersion


def handle(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def doc_id_of(app, ws, title):
    with handle(app, ws).session() as s:
        return s.scalar(select(Document.id).where(Document.title == title))


def upload_version(client, ws, doc_id, filename, data, label=""):
    return client.post(
        f"/w/{ws}/documentos/{doc_id}/version",
        data={"file": (io.BytesIO(data), filename), "version_label": label},
        content_type="multipart/form-data",
    )


def search(client, ws, **params):
    return client.get(f"/w/{ws}/buscar", query_string=params).get_data(as_text=True)


V1 = build_pdf(["Política de accesos. Versión antigua con el término ANTIGUALLA-1."])
V2 = build_pdf(["Política de accesos. Versión vigente con el término NOVEDAD-2."])


# --- DOCX through the web ------------------------------------------------------------


def test_docx_upload_is_processed_and_searchable(app, client, docx_bytes):
    ws = create_workspace(client)
    upload(client, ws, "bajas.docx", docx_bytes)
    run_worker(app)
    html = search(client, ws, q="brumalia")
    assert "bajas.docx" in html
    assert "Revocación de accesos" in html
    assert "Página" not in html  # DOCX never shows invented page numbers


def test_docx_zip_bomb_is_rejected_on_upload(app, client):
    from conftest import build_docx, docx_paragraph

    bomb = build_docx(docx_paragraph("x"), extra={"word/media/r.bin": b"\0" * 60_000_000})
    ws = create_workspace(client)
    upload(client, ws, "bomba.docx", bomb)
    assert "bomba ZIP" in client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    with handle(app, ws).session() as s:
        assert s.scalars(select(DocumentVersion)).all() == []


# --- Versions -----------------------------------------------------------------------


def test_new_version_supersedes_previous_once_processed(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    run_worker(app)
    doc_id = doc_id_of(app, ws, "politica.pdf")

    resp = upload_version(client, ws, doc_id, "politica_v2.pdf", V2, label="v2")
    assert resp.status_code == 302
    # Until the new version is processed, the previous one stays current.
    assert "Página 1" in search(client, ws, q="antigualla")

    run_worker(app)
    assert "Sin resultados" in search(client, ws, q="antigualla")
    assert "Página 1" in search(client, ws, q="novedad")

    # The old version is kept and can be searched explicitly, clearly labelled.
    html = search(client, ws, q="antigualla", anteriores="1")
    assert "Versión sustituida" in html
    with handle(app, ws).session() as s:
        versions = s.scalars(select(DocumentVersion).order_by(DocumentVersion.id)).all()
        assert len(versions) == 2
        assert versions[0].superseded_at is not None
        assert versions[1].superseded_at is None
        assert versions[1].supersedes_id == versions[0].id
        assert versions[1].version_label == "v2"
    files = [p for p in handle(app, ws).files_dir.rglob("*") if p.is_file()]
    assert len(files) == 2  # historical originals are never deleted automatically

    detail = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    assert "Historial de versiones" in detail
    assert "Sustituida" in detail
    assert "Vigente" in detail
    old_id = versions[0].id
    old = client.get(f"/w/{ws}/documentos/{doc_id}?version={old_id}").get_data(as_text=True)
    assert "ANTIGUALLA-1" in old
    assert "versión sustituida" in old.lower()
    original = client.get(f"/w/{ws}/documentos/{doc_id}/original?version={old_id}")
    assert original.data == V1


def test_failed_new_version_keeps_previous_current(app, client):
    from datetime import timedelta as td

    from nexo.storage.db import utcnow
    from nexo.storage.workspace_models import Job

    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    run_worker(app)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    upload_version(client, ws, doc_id, "rota.pdf", b"%PDF-1.7\n\x00roto")
    for _ in range(3):
        run_worker(app)
        with handle(app, ws).session() as s:
            for job in s.scalars(select(Job)):
                job.run_after = utcnow() - td(seconds=1)
            s.commit()
    assert "Página 1" in search(client, ws, q="antigualla")
    with handle(app, ws).session() as s:
        first = s.scalars(select(DocumentVersion).order_by(DocumentVersion.id)).first()
        assert first.superseded_at is None


def test_same_file_as_new_version_is_rejected(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    upload_version(client, ws, doc_id, "igual.pdf", V1)
    page = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    assert "ya existe" in page
    with handle(app, ws).session() as s:
        assert len(s.scalars(select(DocumentVersion)).all()) == 1


def test_new_version_requires_write_access(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    client.post(f"/w/{ws}/archivar")
    assert upload_version(client, ws, doc_id, "v2.pdf", V2).status_code == 403


def test_deleting_document_removes_every_version(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    run_worker(app)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    upload_version(client, ws, doc_id, "v2.pdf", V2)
    run_worker(app)
    client.post(f"/w/{ws}/documentos/{doc_id}/eliminar")
    with handle(app, ws).session() as s:
        assert s.scalars(select(Chunk)).all() == []
    assert not [p for p in handle(app, ws).files_dir.rglob("*") if p.is_file()]
    assert "Sin resultados" in search(client, ws, q="antigualla", anteriores="1")


# --- Metadata, categories and tags ---------------------------------------------------


def set_metadata(client, ws, doc_id, **fields):
    data = {
        "title": "politica.pdf",
        "category": "",
        "tags": "",
        "owner_department": "",
        "confidentiality": "",
        "document_date": "",
        "valid_until": "",
    }
    data.update(fields)
    return client.post(f"/w/{ws}/documentos/{doc_id}/metadatos", data=data)


def test_metadata_are_saved_and_shown(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    resp = set_metadata(
        client,
        ws,
        doc_id,
        title="Política de accesos",
        category="Políticas",
        tags="accesos, seguridad,  Accesos ",
        owner_department="Seguridad de la Información",
        confidentiality="interna",
        document_date="2026-03-01",
        valid_until="2027-03-01",
    )
    assert resp.status_code == 302
    detail = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    for text in [
        "Política de accesos",
        "Políticas",
        "accesos",
        "seguridad",
        "Seguridad de la Información",
        "Interna",
        "01/03/2026",
        "01/03/2027",
    ]:
        assert text in detail, text
    assert detail.count(">accesos<") == 1  # duplicated tags are merged


def test_invalid_metadata_is_rejected(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    assert set_metadata(client, ws, doc_id, confidentiality="secretisimo").status_code == 400
    assert set_metadata(client, ws, doc_id, document_date="ayer").status_code == 400
    assert set_metadata(client, ws, doc_id, title="").status_code == 400
    assert (
        set_metadata(
            client, ws, doc_id, document_date="2027-01-01", valid_until="2026-01-01"
        ).status_code
        == 400
    )


def test_expired_document_is_flagged(app, client):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    run_worker(app)
    doc_id = doc_id_of(app, ws, "politica.pdf")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    set_metadata(client, ws, doc_id, valid_until=yesterday)
    assert "Caducado" in client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    assert "Caducado" in search(client, ws, q="antigualla")


def test_filters_by_category_and_tag(app, client, markdown_bytes):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    upload(client, ws, "revision.md", markdown_bytes)
    run_worker(app)
    pdf_id = doc_id_of(app, ws, "politica.pdf")
    set_metadata(client, ws, pdf_id, category="Políticas", tags="accesos")

    listing = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    cat_id = re.search(r'<option value="(\d+)"[^>]*>Políticas</option>', listing).group(1)
    filtered = client.get(f"/w/{ws}/documentos?categoria={cat_id}").get_data(as_text=True)
    assert "politica.pdf" in filtered
    assert "revision.md" not in filtered
    by_tag = client.get(f"/w/{ws}/documentos?etiqueta=accesos").get_data(as_text=True)
    assert "politica.pdf" in by_tag
    assert "revision.md" not in by_tag

    # Search filters: both documents contain "de", only one is in the category.
    both = search(client, ws, q="de")
    assert "politica.pdf" in both
    assert "revision.md" in both
    only = search(client, ws, q="de", categoria=cat_id)
    assert "politica.pdf" in only
    assert "revision.md" not in only
    tagged = search(client, ws, q="de", etiqueta="accesos")
    assert "revision.md" not in tagged


def test_categories_are_per_workspace(app, client):
    ws_a = create_workspace(client, "A")
    ws_b = create_workspace(client, "B")
    upload(client, ws_a, "politica.pdf", V1)
    set_metadata(client, ws_a, doc_id_of(app, ws_a, "politica.pdf"), category="Secreta-A")
    assert "Secreta-A" not in client.get(f"/w/{ws_b}/documentos").get_data(as_text=True)


# --- Viewer ---------------------------------------------------------------------------


def test_detail_shows_section_navigation(app, client, markdown_bytes):
    ws = create_workspace(client)
    upload(client, ws, "revision.md", markdown_bytes)
    run_worker(app)
    doc_id = doc_id_of(app, ws, "revision.md")
    html = client.get(f"/w/{ws}/documentos/{doc_id}").get_data(as_text=True)
    assert "Apartados" in html
    nav = re.findall(r'class="toc__link" href="#f(\d+)"', html)
    assert len(nav) >= 3
    for chunk_id in nav:
        assert f'id="f{chunk_id}"' in html


def test_version_parameter_from_other_document_returns_404(app, client, markdown_bytes):
    ws = create_workspace(client)
    upload(client, ws, "politica.pdf", V1)
    upload(client, ws, "revision.md", markdown_bytes)
    pdf_id = doc_id_of(app, ws, "politica.pdf")
    md_id = doc_id_of(app, ws, "revision.md")
    with handle(app, ws).session() as s:
        md_version = s.scalar(
            select(DocumentVersion.id).where(DocumentVersion.document_id == md_id)
        )
    assert client.get(f"/w/{ws}/documentos/{pdf_id}?version={md_version}").status_code == 404
    url = f"/w/{ws}/documentos/{pdf_id}/original?version={md_version}"
    assert client.get(url).status_code == 404
    assert client.get(f"/w/{ws}/documentos/{pdf_id}?version=abc").status_code == 404
