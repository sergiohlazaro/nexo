import re
import sqlite3
import stat
from datetime import timedelta

from sqlalchemy import select

from conftest import create_workspace, run_worker, upload
from nexo.storage.db import utcnow
from nexo.storage.workspace_models import Chunk, DocumentVersion, Job


def handle(app, ws):
    return app.extensions["nexo"].workspace_store.open(ws)


def only_version(app, ws) -> DocumentVersion:
    with handle(app, ws).session() as s:
        return s.scalars(select(DocumentVersion)).one()


def test_pdf_goes_pending_processing_completed(app, client, pdf_bytes):
    ws = create_workspace(client)
    resp = upload(client, ws, "control_accesos.pdf", pdf_bytes)
    assert resp.status_code == 302
    version = only_version(app, ws)
    assert version.status == "pending"
    page = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    assert "Pendiente" in page
    assert 'hx-trigger="every 2s"' in page  # the row polls while not finished

    seen = []
    from nexo.ingestion import sandbox as pipeline  # parsing goes through the sandbox module

    original = pipeline.extract

    def spy(kind, path, *args):
        seen.append(only_version(app, ws).status)
        return original(kind, path, *args)

    pipeline.extract = spy
    try:
        assert run_worker(app) == 1
    finally:
        pipeline.extract = original
    assert seen == ["processing"]

    version = only_version(app, ws)
    assert version.status == "completed"
    assert version.page_count == 3
    assert version.chunk_count >= 3
    row = client.get(f"/w/{ws}/documentos/{version.document_id}/fila").get_data(as_text=True)
    assert "Completado" in row
    assert "hx-trigger" not in row


def test_original_is_stored_by_hash_with_private_permissions(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "../../malicioso.pdf", pdf_bytes)
    version = only_version(app, ws)
    files = list((handle(app, ws).files_dir).rglob("*"))
    stored = [f for f in files if f.is_file()]
    assert len(stored) == 1
    assert stored[0].name == version.sha256
    assert stored[0].parent.name == version.sha256[:2]
    assert stat.S_IMODE(stored[0].stat().st_mode) == 0o600
    assert version.original_filename == "malicioso.pdf"


def test_search_returns_fragment_with_page_and_link_to_that_page(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "control_accesos.pdf", pdf_bytes)
    run_worker(app)
    html = client.get(f"/w/{ws}/buscar?q=ZORVATEK-07").get_data(as_text=True)
    assert "control_accesos.pdf" in html
    assert "Página 2" in html
    assert "<mark>" in html
    match = re.search(r'href="(/w/[^"]+/documentos/\d+/original)#page=2"', html)
    assert match, html
    resp = client.get(match.group(1))
    assert resp.status_code == 200
    assert resp.mimetype == "application/pdf"
    assert resp.data == pdf_bytes


def test_search_ignores_accents(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    run_worker(app)
    html = client.get(f"/w/{ws}/buscar?q=aprobacion").get_data(as_text=True)
    assert "Página 2" in html


def test_markdown_results_link_to_section(app, client, markdown_bytes):
    ws = create_workspace(client)
    upload(client, ws, "revision.md", markdown_bytes)
    run_worker(app)
    html = client.get(f"/w/{ws}/buscar?q=QUILLBERRY").get_data(as_text=True)
    assert "Pasos &gt; Ejecución" in html
    match = re.search(r'href="(/w/[^"]+/documentos/\d+)#f(\d+)"', html)
    assert match
    detail = client.get(match.group(1)).get_data(as_text=True)
    assert f'id="f{match.group(2)}"' in detail


def test_match_in_section_title_is_highlighted(app, client, markdown_bytes):
    ws = create_workspace(client)
    upload(client, ws, "revision.md", markdown_bytes)
    run_worker(app)
    html = client.get(f"/w/{ws}/buscar?q=aprobacion").get_data(as_text=True)
    # The term only appears in the heading "Aprobación", not in the paragraph text.
    assert "&gt; <mark>Aprobación</mark>" in html


def test_section_title_is_escaped_when_highlighted(app, client):
    ws = create_workspace(client)
    data = "# Política <b>interna</b>\n\nTexto del apartado.\n".encode()
    upload(client, ws, "html.md", data)
    run_worker(app)
    html = client.get(f"/w/{ws}/buscar?q=interna").get_data(as_text=True)
    assert "&lt;b&gt;<mark>interna</mark>&lt;/b&gt;" in html
    assert "<b>interna</b>" not in html


def test_fts_syntax_in_query_does_not_error(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    run_worker(app)
    for q in ['"', "NEAR(", "text:*", "a OR", "(((", "^"]:
        assert client.get(f"/w/{ws}/buscar", query_string={"q": q}).status_code == 200


def test_same_term_in_other_workspace_returns_nothing(app, client, pdf_bytes):
    ws_a = create_workspace(client, "A")
    ws_b = create_workspace(client, "B")
    upload(client, ws_a, "a.pdf", pdf_bytes)
    run_worker(app)
    assert "Página 2" in client.get(f"/w/{ws_a}/buscar?q=ZORVATEK").get_data(as_text=True)
    html_b = client.get(f"/w/{ws_b}/buscar?q=ZORVATEK").get_data(as_text=True)
    assert "Sin resultados" in html_b
    assert "Página 2" not in html_b


def test_document_of_other_workspace_is_not_reachable(app, client, pdf_bytes):
    ws_a = create_workspace(client, "A")
    ws_b = create_workspace(client, "B")
    upload(client, ws_a, "a.pdf", pdf_bytes)
    doc_id = only_version(app, ws_a).document_id
    assert client.get(f"/w/{ws_a}/documentos/{doc_id}/original").status_code == 200
    assert client.get(f"/w/{ws_b}/documentos/{doc_id}/original").status_code == 404
    assert client.get(f"/w/{ws_b}/documentos/{doc_id}").status_code == 404


def test_path_traversal_in_document_urls_returns_404(client):
    ws = create_workspace(client)
    for path in [
        f"/w/{ws}/documentos/..%2F..%2Fnexo.db/original",
        f"/w/{ws}/documentos/../../nexo.db",
        f"/w/{ws}/documentos/%2e%2e/original",
        f"/w/{ws}/documentos/1/original/../../../etc/passwd",
    ]:
        assert client.get(path).status_code == 404, path


def test_duplicate_upload_is_detected(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    resp = upload(client, ws, "copia.pdf", pdf_bytes)
    assert resp.status_code == 302
    page = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    assert "ya existe" in page
    with handle(app, ws).session() as s:
        assert len(s.scalars(select(DocumentVersion)).all()) == 1


def test_fake_pdf_is_rejected_and_not_stored(app, client):
    ws = create_workspace(client)
    upload(client, ws, "factura.pdf", b"PK\x03\x04 esto es un zip")
    page = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    assert "no es un PDF" in page
    with handle(app, ws).session() as s:
        assert s.scalars(select(DocumentVersion)).all() == []
    assert not [p for p in handle(app, ws).files_dir.rglob("*") if p.is_file()]


def test_oversized_upload_is_rejected(app, client):
    ws = create_workspace(client)
    big = b"a" * (3 * 1024 * 1024)  # limit in tests is 2 MB
    resp = upload(client, ws, "grande.txt", big)
    assert resp.status_code == 413
    assert "tamaño máximo" in resp.get_data(as_text=True)
    tmp = app.extensions["nexo"].settings.tmp_dir
    assert not list(tmp.iterdir())


def test_delete_document_removes_chunks_index_and_file(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    run_worker(app)
    version = only_version(app, ws)
    resp = client.post(f"/w/{ws}/documentos/{version.document_id}/eliminar")
    assert resp.status_code == 302
    html = client.get(f"/w/{ws}/buscar?q=ZORVATEK").get_data(as_text=True)
    assert "Sin resultados" in html

    db = app.extensions["nexo"].workspace_store.db_path(ws)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM job").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM chunk_fts_docsize").fetchone()[0] == 0
        conn.execute("INSERT INTO chunk_fts(chunk_fts) VALUES('integrity-check')")
    finally:
        conn.close()
    assert not [p for p in handle(app, ws).files_dir.rglob("*") if p.is_file()]
    assert client.get(f"/w/{ws}/documentos/{version.document_id}").status_code == 404
    # Re-uploading the same file is allowed after deletion.
    upload(client, ws, "a.pdf", pdf_bytes)
    assert "ya existe" not in client.get(f"/w/{ws}/documentos").get_data(as_text=True)


def test_failing_extraction_ends_in_error_after_retries(app, client):
    ws = create_workspace(client)
    # Valid header, broken body: passes validation, fails in the parser.
    upload(client, ws, "roto.pdf", b"%PDF-1.7\n" + b"\x00garbage" * 50)
    for _ in range(3):
        run_worker(app)
        with handle(app, ws).session() as s:
            for job in s.scalars(select(Job)):
                job.run_after = utcnow() - timedelta(seconds=1)
            s.commit()
    version = only_version(app, ws)
    assert version.status == "error"
    assert "/" not in version.status_detail  # no internal paths
    with handle(app, ws).session() as s:
        job = s.scalars(select(Job)).one()
        assert job.status == "failed"
        assert job.attempts == 3
    page = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    assert "Error" in page
    assert "Reintentar" in page


def test_retry_requeues_failed_document(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    version = only_version(app, ws)
    with handle(app, ws).session() as s:
        s.get(DocumentVersion, version.id).status = "error"
        s.scalars(select(Job)).one().status = "failed"
        s.commit()
    resp = client.post(f"/w/{ws}/documentos/{version.document_id}/reintentar")
    assert resp.status_code == 302
    assert only_version(app, ws).status == "pending"
    run_worker(app)
    assert only_version(app, ws).status == "completed"


def test_job_with_expired_lease_is_recovered(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    with handle(app, ws).session() as s:  # simulate a worker killed mid-job
        job = s.scalars(select(Job)).one()
        job.status = "running"
        job.attempts = 1
        job.lease_until = utcnow() - timedelta(minutes=1)
        s.get(DocumentVersion, job.target_id).status = "processing"
        s.commit()
    assert run_worker(app) == 1
    assert only_version(app, ws).status == "completed"


def test_reprocessing_is_idempotent(app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    run_worker(app)
    first = only_version(app, ws).chunk_count
    version = only_version(app, ws)
    client.post(f"/w/{ws}/documentos/{version.document_id}/reintentar")
    run_worker(app)
    with handle(app, ws).session() as s:
        assert len(s.scalars(select(Chunk)).all()) == first


def test_data_survives_restart(settings, app, client, pdf_bytes):
    ws = create_workspace(client)
    upload(client, ws, "a.pdf", pdf_bytes)
    run_worker(app)
    app.extensions["nexo"].close()

    from conftest import add_user, login  # noqa: F401
    from nexo import create_app

    app2 = create_app(settings)
    app2.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    try:
        c2 = app2.test_client()
        login(c2)
        assert "Página 2" in c2.get(f"/w/{ws}/buscar?q=ZORVATEK").get_data(as_text=True)
        assert "a.pdf" in c2.get(f"/w/{ws}/documentos").get_data(as_text=True)
    finally:
        app2.extensions["nexo"].close()


def test_new_formats_are_indexed_and_searchable(app, client):
    from conftest import build_eml, build_pptx, build_xlsx

    ws = create_workspace(client)
    files = {
        "turnos.xlsx": build_xlsx({"Guardias": [["Día", "Equipo"], ["Sábado", "PELICANO-2"]]}),
        "plan.pptx": build_pptx([["Continuidad", "Punto de reunión GAVIOTA-4"]]),
        "ext.csv": "nombre,extensión\nCAU,CORMORAN-1\n".encode(),
        "srv.json": b'{"servicio": {"nombre": "ALBATROS-9"}}',
        "aviso.eml": build_eml(body="Corte programado del servicio FLAMENCO-3."),
    }
    for name, data in files.items():
        assert upload(client, ws, name, data).status_code == 302
    assert run_worker(app) == len(files)
    for code in ("pelicano", "gaviota", "cormoran", "albatros", "flamenco"):
        html = client.get(f"/w/{ws}/buscar?q={code}").get_data(as_text=True)
        assert "Sin resultados" not in html and "<mark>" in html, code
    listing = client.get(f"/w/{ws}/documentos").get_data(as_text=True)
    for label in ("Excel", "PowerPoint", "CSV", "JSON", "Correo"):
        assert label in listing
