"""Isolated document parsing with bubblewrap (criterion 6.12)."""

import shutil
import socket
from dataclasses import replace

import pytest

from conftest import build_pdf, create_workspace, run_worker, upload
from nexo.ingestion import sandbox
from nexo.ingestion.extractors import ExtractionError, extract

pytestmark = pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap no instalado")


@pytest.fixture
def sandboxed(settings):
    return replace(settings, parser_sandbox="required", parser_timeout_s=20, parser_memory_mb=512)


def test_sandboxed_extraction_matches_in_process(tmp_path, sandboxed, pdf_bytes):
    path = tmp_path / "doc.pdf"
    path.write_bytes(pdf_bytes)
    isolated = sandbox.run_extraction("pdf", path, sandboxed)
    direct = extract("pdf", path)
    assert isolated.units == direct.units
    assert isolated.page_count == direct.page_count == 3


def test_extraction_errors_are_reported_from_the_sandbox(tmp_path, sandboxed):
    path = tmp_path / "roto.pdf"
    path.write_bytes(b"%PDF-1.7\n\x00roto")
    with pytest.raises(ExtractionError, match="PDF"):
        sandbox.run_extraction("pdf", path, sandboxed)


def test_sandbox_has_no_network_no_writes_and_no_data_dir(sandboxed, tmp_path):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        sandboxed.data_dir.mkdir(parents=True, exist_ok=True)
        (sandboxed.data_dir / "secreto.txt").write_text("dato de cliente")
        report = sandbox.check(sandboxed, probe_port=port)
    assert report["isolated"] is True
    assert report["network"] == "bloqueada"
    assert report["write"] == "bloqueada"
    assert report["data_dir"] == "invisible"


def test_time_limit_ends_in_error(sandboxed):
    with pytest.raises(ExtractionError, match="tiempo máximo"):
        sandbox.run_probe(replace(sandboxed, parser_timeout_s=1), ["sleep", "5"])


def test_memory_limit_ends_in_error(sandboxed):
    with pytest.raises(ExtractionError, match="memoria"):
        sandbox.run_probe(replace(sandboxed, parser_memory_mb=256), ["alloc", "1024"])


def test_required_mode_without_bubblewrap_refuses(monkeypatch, sandboxed, tmp_path):
    monkeypatch.setattr(sandbox.shutil, "which", lambda name: None)
    path = tmp_path / "a.txt"
    path.write_text("hola")
    with pytest.raises(ExtractionError, match="aislamiento"):
        sandbox.run_extraction("text", path, sandboxed)


def test_worker_processes_documents_in_the_sandbox(settings, tmp_path):
    from conftest import add_user, login
    from nexo import create_app

    app = create_app(replace(settings, parser_sandbox="required"))
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    try:
        add_user(app)
        client = app.test_client()
        login(client)
        ws = create_workspace(client)
        upload(client, ws, "a.pdf", build_pdf(["Texto aislado con el código QUARZO-3."]))
        assert run_worker(app) == 1
        html = client.get(f"/w/{ws}/buscar?q=quarzo").get_data(as_text=True)
        assert "Página 1" in html
    finally:
        app.extensions["nexo"].close()


def test_new_formats_are_parsed_inside_the_sandbox(tmp_path, sandboxed):
    from conftest import build_eml, build_xlsx

    for kind, data in (
        ("xlsx", build_xlsx({"H": [["a", "b"]]})),
        ("eml", build_eml()),
    ):
        path = tmp_path / f"f.{kind}"
        path.write_bytes(data)
        assert sandbox.run_extraction(kind, path, sandboxed).units == extract(kind, path).units
