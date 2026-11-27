"""Shared fixtures. Every test runs against a fresh data directory under tmp_path,
with synthetic documents only."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pymupdf
import pytest
from flask import Flask
from flask.testing import FlaskClient

from nexo import create_app
from nexo.config import Settings
from nexo.jobs.worker import Worker
from nexo.services import auth

FIXTURES = Path(__file__).parent / "fixtures"
USERNAME = "ana"
PASSWORD = "contraseña-de-prueba-1"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        secret_key="clave-de-pruebas-" * 3,
        data_dir=tmp_path / "data",
        testing=True,
        extra_allowed_hosts=("localhost",),
        # Port 9 (discard) on loopback: nothing listens, so the AI is "unavailable".
        llm_base_url="http://127.0.0.1:9/v1",
        max_upload_mb=2,
    )


def _make_app(settings: Settings, csrf: bool) -> Flask:
    app = create_app(settings)
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=csrf)
    return app


@pytest.fixture
def app(settings: Settings):
    app = _make_app(settings, csrf=False)
    yield app
    app.extensions["nexo"].close()


@pytest.fixture
def csrf_app(settings: Settings):
    app = _make_app(settings, csrf=True)
    yield app
    app.extensions["nexo"].close()


def add_user(app: Flask, username: str = USERNAME, password: str = PASSWORD) -> int:
    with app.extensions["nexo"].global_store.session() as s:
        user = auth.create_user(s, username, password)
        s.commit()
        return user.id


def login(client: FlaskClient, username: str = USERNAME, password: str = PASSWORD):
    return client.post("/login", data={"username": username, "password": password})


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    add_user(app)
    c = app.test_client()
    resp = login(c)
    assert resp.status_code == 302, resp.data
    return c


def create_workspace(client: FlaskClient, name: str = "Cliente Sintético") -> str:
    resp = client.post("/espacios/nuevo", data={"name": name, "description": "", "area": ""})
    assert resp.status_code == 302, resp.data
    match = re.search(r"/w/([0-9a-f-]{36})/", resp.headers["Location"])
    assert match, resp.headers["Location"]
    return match.group(1)


def upload(client: FlaskClient, ws: str, filename: str, data: bytes):
    return client.post(
        f"/w/{ws}/documentos/subir",
        data={"files": [(io.BytesIO(data), filename)]},
        content_type="multipart/form-data",
    )


def run_worker(app: Flask) -> int:
    ctx = app.extensions["nexo"]
    return Worker(ctx.settings, ctx.global_store, ctx.workspace_store).run_once()


def build_pdf(pages: list[str], toc: list[tuple[int, str, int]] | None = None) -> bytes:
    """Build a synthetic PDF with one text block per page."""
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11)
    if toc:
        doc.set_toc([list(item) for item in toc])
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def pdf_bytes() -> bytes:
    return build_pdf(
        [
            "Procedimiento de control de accesos.\n\nIntroducción general del documento.",
            "Para solicitar acceso a una aplicación se abre un ticket. La aprobación "
            "corresponde al responsable de Seguridad. Código interno ZORVATEK-07.",
            "Anexo con definiciones.",
        ],
        toc=[(1, "Introducción", 1), (1, "Solicitud de acceso", 2), (1, "Anexo", 3)],
    )


@pytest.fixture
def markdown_bytes() -> bytes:
    return (FIXTURES / "procedimiento_revision.md").read_bytes()
