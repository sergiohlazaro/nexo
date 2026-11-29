"""Local folder connector (criterion 7.3)."""

import json

import pytest
from sqlalchemy import select

from conftest import create_workspace, run_worker
from nexo.storage.workspace_models import ConnectorSource, Document, DocumentVersion


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "carpeta_cliente"
    (root / "sub").mkdir(parents=True)
    (root / "a.md").write_text("# Norma\n\nCódigo NUTRIA-1.\n")
    (root / "b.txt").write_text("Nota con el código LINCE-2.")
    (root / "sub" / "c.csv").write_text("equipo,código\nRedes,TEJON-3\n")
    (root / "programa.exe").write_bytes(b"MZ\x90\x00")
    (root / ".oculto.md").write_text("no")
    (root / "~$borrador.docx").write_bytes(b"x")
    (root / "enlace.md").symlink_to(root / "a.md")
    return root


def store(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def add_source(client, ws, path):
    return client.post(f"/w/{ws}/carpetas", data={"path": str(path)})


def sync(app, client, ws):
    with store(app, ws).session() as s:
        source_id = s.scalar(select(ConnectorSource.id))
    resp = client.post(f"/w/{ws}/carpetas/{source_id}/sincronizar")
    assert resp.status_code == 302
    run_worker(app)
    with store(app, ws).session() as s:
        return json.loads(s.get(ConnectorSource, source_id).last_report_json)


def titles(app, ws):
    with store(app, ws).session() as s:
        return sorted(s.scalars(select(Document.title).where(Document.deleted_at.is_(None))).all())


def test_folder_must_be_an_absolute_existing_directory_outside_the_data_dir(
    app, client, settings, tmp_path
):
    ws = create_workspace(client)
    for bad in ("relativa/carpeta", str(tmp_path / "no-existe"), str(settings.data_dir)):
        resp = add_source(client, ws, bad)
        assert resp.status_code == 400, bad
    with store(app, ws).session() as s:
        assert s.scalar(select(ConnectorSource.id)) is None


def test_sync_imports_supported_files_and_reports_the_rest(app, client, folder):
    ws = create_workspace(client)
    assert add_source(client, ws, folder).status_code == 302
    report = sync(app, client, ws)
    assert titles(app, ws) == ["a.md", "b.txt", "c.csv"]
    assert report["imported"] == 3
    assert "programa.exe" in report["ignored"]
    assert not any("oculto" in n or "borrador" in n or "enlace" in n for n in report["ignored"])
    html = client.get(f"/w/{ws}/buscar?q=tejon").get_data(as_text=True)
    assert "<mark>" in html
    page = client.get(f"/w/{ws}/carpetas").get_data(as_text=True)
    assert "carpeta_cliente" in page and "programa.exe" in page


def test_changed_files_become_new_versions_and_nothing_is_deleted(app, client, folder):
    ws = create_workspace(client)
    add_source(client, ws, folder)
    sync(app, client, ws)
    (folder / "a.md").write_text("# Norma\n\nCódigo NUTRIA-1, revisado.\n")
    (folder / "b.txt").unlink()
    report = sync(app, client, ws)
    assert report["new_versions"] == 1 and report["imported"] == 0 and report["unchanged"] == 1
    assert report["missing"] == ["b.txt"]
    assert titles(app, ws) == ["a.md", "b.txt", "c.csv"]
    with store(app, ws).session() as s:
        doc = s.scalar(select(Document).where(Document.title == "a.md"))
        versions = s.scalars(
            select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
        ).all()
    assert len(versions) == 2


def test_documents_deleted_in_nexo_are_not_reimported(app, client, folder):
    ws = create_workspace(client)
    add_source(client, ws, folder)
    sync(app, client, ws)
    with store(app, ws).session() as s:
        doc_id = s.scalar(select(Document.id).where(Document.title == "b.txt"))
    client.post(f"/w/{ws}/documentos/{doc_id}/eliminar")
    report = sync(app, client, ws)
    assert "b.txt" not in titles(app, ws)
    assert report["skipped_deleted"] == ["b.txt"]


def test_removing_a_source_keeps_its_documents(app, client, folder):
    ws = create_workspace(client)
    add_source(client, ws, folder)
    sync(app, client, ws)
    with store(app, ws).session() as s:
        source_id = s.scalar(select(ConnectorSource.id))
    client.post(f"/w/{ws}/carpetas/{source_id}/quitar")
    with store(app, ws).session() as s:
        assert s.scalar(select(ConnectorSource.id)) is None
    assert len(titles(app, ws)) == 3
