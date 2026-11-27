"""DOCX support: validation of the ZIP container and structure-aware extraction."""

from pathlib import Path

import pytest

from conftest import build_docx, docx_paragraph
from nexo.ingestion.extractors import ExtractionError, extract
from nexo.ingestion.validation import UploadRejectedError, detect_kind

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def write(tmp_path: Path, data: bytes) -> Path:
    path = tmp_path / "f"
    path.write_bytes(data)
    return path


def test_valid_docx_is_accepted(tmp_path, docx_bytes):
    assert detect_kind("Baja.DOCX", write(tmp_path, docx_bytes)) == ("docx", DOCX_MIME)


def test_docx_extension_with_non_zip_content_is_rejected(tmp_path, pdf_bytes):
    with pytest.raises(UploadRejectedError, match="no es un documento Word"):
        detect_kind("informe.docx", write(tmp_path, pdf_bytes))


def test_zip_without_word_document_is_rejected(tmp_path):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hola.txt", "no es word")
    with pytest.raises(UploadRejectedError, match="no es un documento Word"):
        detect_kind("falso.docx", write(tmp_path, buf.getvalue()))


def test_zip_bomb_is_rejected(tmp_path):
    bomb = build_docx(docx_paragraph("x"), extra={"word/media/relleno.bin": b"\0" * 60_000_000})
    assert len(bomb) < 1_000_000  # tiny on disk, huge once decompressed
    with pytest.raises(UploadRejectedError, match="descompresión"):
        detect_kind("bomba.docx", write(tmp_path, bomb))


def test_too_many_entries_is_rejected(tmp_path):
    extra = {f"word/media/{i}.bin": b"x" for i in range(3000)}
    with pytest.raises(UploadRejectedError, match="demasiados ficheros"):
        detect_kind("muchos.docx", write(tmp_path, build_docx("", extra=extra)))


def test_macro_enabled_document_is_rejected(tmp_path):
    macro = build_docx(
        docx_paragraph("x"),
        content_type="application/vnd.ms-word.document.macroEnabled.main+xml",
        extra={"word/vbaProject.bin": b"VBA"},
    )
    with pytest.raises(UploadRejectedError, match="macros"):
        detect_kind("con_macros.docx", write(tmp_path, macro))


def test_external_entities_are_never_resolved(tmp_path):
    xxe = build_docx(
        docx_paragraph("&xxe;"),
        document_prefix='<?xml version="1.0"?><!DOCTYPE d [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>',
    )
    path = write(tmp_path, xxe)
    detect_kind("xxe.docx", path)  # the container itself is valid
    with pytest.raises(ExtractionError, match="no permitidas"):
        extract("docx", path)


def test_billion_laughs_is_blocked(tmp_path):
    lol = (
        '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
    )
    path = write(tmp_path, build_docx(docx_paragraph("&b;"), document_prefix=lol))
    with pytest.raises(ExtractionError):
        extract("docx", path)


def test_docx_extraction_builds_sections_and_tables(tmp_path, docx_bytes):
    result = extract("docx", write(tmp_path, docx_bytes))
    paths = [u.section_path for u in result.units]
    assert paths == [
        "Procedimiento sintético de bajas",
        "Procedimiento sintético de bajas > Revocación de accesos",
    ]
    revocation = result.units[1]
    assert "BRUMALIA-5" in revocation.text
    assert "Sistema | Responsable" in revocation.text
    assert "Correo | Equipo de Sistemas" in revocation.text
    assert all(u.page is None for u in result.units)  # DOCX has no reliable pages
    assert result.page_count is None


def test_headings_detected_by_style_name_in_english_and_outline_level(tmp_path):
    body = (
        docx_paragraph("Uno", "Heading1")
        + docx_paragraph("texto uno")
        + '<w:p><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:r><w:t>Dos</w:t></w:r></w:p>'
        + docx_paragraph("texto dos")
    )
    data = build_docx(body, styles={"Heading1": "heading 1"})
    result = extract("docx", write(tmp_path, data))
    assert [u.section_path for u in result.units] == ["Uno", "Uno > Dos"]
