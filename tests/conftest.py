"""Shared fixtures. Every test runs against a fresh data directory under tmp_path,
with synthetic documents only."""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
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
        parser_sandbox="off",  # isolation is covered by tests/integration/test_sandbox.py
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
    return Worker(
        ctx.settings, ctx.global_store, ctx.workspace_store, embedder=ctx.embedder, llm=ctx.llm
    ).run_once()


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class FakeEmbedder:
    """Deterministic bag-of-words embeddings: texts sharing words get similar vectors.
    Lets semantic search be tested without LM Studio."""

    dim = 256

    def __init__(self, model: str = "fake-emb", dim: int = 256) -> None:
        self.model = model
        self.dim = dim
        self.available = True
        self.calls = 0
        self.embedded: list[str] = []  # document texts actually embedded (not queries)

    def embed(self, texts, *, query=False):
        from nexo.ai.provider import AIUnavailableError

        if not self.available:
            raise AIUnavailableError("IA no disponible: servidor simulado parado.")
        self.calls += 1
        if not query:
            self.embedded.extend(texts)
        vectors = []
        for text in texts:
            v = [0.0] * self.dim
            for word in re.findall(r"\w{3,}", _fold(text)):
                v[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0  # noqa: S324
            v[0] += 0.01
            norm = sum(x * x for x in v) ** 0.5
            vectors.append([x / norm for x in v])
        return vectors


class FakeLLM:
    """Scripted chat model: returns `self.reply` (dict, or a callable on the messages)."""

    chat_model = "fake-chat"

    def __init__(self) -> None:
        self.reply = {"afirmaciones": [], "no_encontrado": []}
        self.calls: list = []
        self.available = True

    def chat_json(self, messages, schema, schema_name, max_tokens=800):
        from nexo.ai.provider import AIUnavailableError

        if not self.available:
            raise AIUnavailableError("IA no disponible: servidor simulado parado.")
        self.calls.append(messages)
        reply = self.reply(messages) if callable(self.reply) else self.reply
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def ai(app):
    """Attach fake AI providers to the app (and its worker)."""
    ctx = app.extensions["nexo"]
    ctx.embedder = FakeEmbedder()
    ctx.llm = FakeLLM()
    return ctx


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


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DOCX_CT = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="{main}"/></Types>'
)
DOCX_MAIN_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def docx_paragraph(text: str, style: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{ppr}<w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def docx_table(rows: list[list[str]]) -> str:
    body = "".join(
        "<w:tr>" + "".join(f"<w:tc>{docx_paragraph(c)}</w:tc>" for c in row) + "</w:tr>"
        for row in rows
    )
    return f"<w:tbl>{body}</w:tbl>"


def build_docx(
    body_xml: str,
    *,
    styles: dict[str, str] | None = None,
    content_type: str = DOCX_MAIN_CT,
    document_prefix: str = "",
    extra: dict[str, bytes] | None = None,
) -> bytes:
    """Build a minimal synthetic DOCX. `styles` maps styleId -> style name."""
    styles = {"Ttulo1": "heading 1", "Ttulo2": "heading 2"} if styles is None else styles
    styles_xml = (
        f'<w:styles xmlns:w="{W_NS}">'
        + "".join(
            f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/></w:style>'
            for sid, name in styles.items()
        )
        + "</w:styles>"
    )
    document = (
        f'{document_prefix}<w:document xmlns:w="{W_NS}"><w:body>{body_xml}</w:body></w:document>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", DOCX_CT.format(main=content_type))
        zf.writestr("word/document.xml", document)
        zf.writestr("word/styles.xml", styles_xml)
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.fixture
def docx_bytes() -> bytes:
    return build_docx(
        docx_paragraph("Procedimiento sintético de bajas", "Ttulo1")
        + docx_paragraph("Documento ficticio para pruebas.")
        + docx_paragraph("Revocación de accesos", "Ttulo2")
        + docx_paragraph("El responsable revoca los accesos el último día. Código BRUMALIA-5.")
        + docx_table([["Sistema", "Responsable"], ["Correo", "Equipo de Sistemas"]])
    )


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
