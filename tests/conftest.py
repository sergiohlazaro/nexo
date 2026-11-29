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
        runtime_dir=tmp_path / "run",  # unlocked key of encrypted installations
    )


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    """Argon2id with production parameters takes ~1 s; tests use cheap ones."""
    from nexo.crypto import primitives

    monkeypatch.setattr(
        primitives, "DEFAULT_KDF", primitives.KdfParams(time_cost=1, memory_kib=8, parallelism=1)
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


# --- Phase 7 formats ----------------------------------------------------------------------

S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
XLSX_MAIN_CT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
PPTX_MAIN_CT = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"


def _ct(main_part: str, main_ct: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/{main_part}" ContentType="{main_ct}"/></Types>'
    )


def build_xlsx(
    sheets: dict[str, list[list[str | int]]],
    *,
    main_ct: str = XLSX_MAIN_CT,
    extra: dict[str, bytes] | None = None,
) -> bytes:
    """Minimal synthetic XLSX: strings go to sharedStrings, ints are numeric cells."""
    strings: list[str] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _ct("xl/workbook.xml", main_ct))
        wb_sheets, rels = [], []
        for i, (name, rows) in enumerate(sheets.items(), start=1):
            wb_sheets.append(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>')
            rels.append(
                f'<Relationship Id="rId{i}" Type="{R_NS}/worksheet" '
                f'Target="worksheets/sheet{i}.xml"/>'
            )
            xml_rows = []
            for r, row in enumerate(rows, start=1):
                cells = []
                for c, value in enumerate(row):
                    ref = f"{chr(65 + c)}{r}"
                    if isinstance(value, int):
                        cells.append(f'<c r="{ref}"><v>{value}</v></c>')
                    else:
                        strings.append(value)
                        cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
                xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
            zf.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f'<worksheet xmlns="{S_NS}"><sheetData>{"".join(xml_rows)}</sheetData></worksheet>',
            )
        zf.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{S_NS}" xmlns:r="{R_NS}"><sheets>{"".join(wb_sheets)}</sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels)
            + "</Relationships>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            f'<sst xmlns="{S_NS}">' + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>",
        )
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()


def build_pptx(slides: list[list[str]], *, main_ct: str = PPTX_MAIN_CT) -> bytes:
    """Minimal synthetic PPTX: each slide is a list of paragraphs (first = title)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _ct("ppt/presentation.xml", main_ct))
        ids, rels = [], []
        for i, paragraphs in enumerate(slides, start=1):
            ids.append(f'<p:sldId id="{255 + i}" r:id="rId{i}"/>')
            rels.append(
                f'<Relationship Id="rId{i}" Type="{R_NS}/slide" Target="slides/slide{i}.xml"/>'
            )
            body = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in paragraphs)
            zf.writestr(
                f"ppt/slides/slide{i}.xml",
                f'<p:sld xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:cSld><p:spTree><p:sp><p:txBody>'
                f"{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
            )
        zf.writestr(
            "ppt/presentation.xml",
            f'<p:presentation xmlns:p="{P_NS}" xmlns:r="{R_NS}"><p:sldIdLst>{"".join(ids)}'
            "</p:sldIdLst></p:presentation>",
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels)
            + "</Relationships>",
        )
    return buf.getvalue()


def build_eml(
    subject: str = "Cambio de turno de guardias",
    body: str = "El Equipo de Operaciones cubre la guardia del sábado. Código TURNO-7.",
    *,
    html: str | None = None,
    attachment: bytes | None = None,
) -> bytes:
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["From"] = "Ana Ficticia <ana@ejemplo.invalid>"
    msg["To"] = "operaciones@ejemplo.invalid"
    msg["Subject"] = subject
    msg["Date"] = "Fri, 27 Nov 2026 10:00:00 +0100"
    if html is not None:
        msg.set_content(html, subtype="html")
    else:
        msg.set_content(body)
    if attachment is not None:
        msg.add_attachment(
            attachment, maintype="application", subtype="octet-stream", filename="malo.exe"
        )
    return msg.as_bytes()


def build_scanned_pdf(lines: list[str]) -> bytes:
    """A PDF whose only page is an image of text (no text layer), like a scan."""
    source = pymupdf.open()
    page = source.new_page()
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + 30 * i), line, fontsize=14)
    pix = page.get_pixmap(dpi=150)
    scanned = pymupdf.open()
    target = scanned.new_page(width=page.rect.width, height=page.rect.height)
    target.insert_image(target.rect, pixmap=pix)
    return scanned.tobytes()
