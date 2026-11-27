import zipfile
from io import BytesIO
from pathlib import Path

import pytest

from conftest import build_pdf
from nexo.ingestion.chunking import chunk_units
from nexo.ingestion.extractors import Unit, extract
from nexo.ingestion.validation import UploadRejectedError, detect_kind


def write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


# --- Validation by magic bytes -------------------------------------------------------


def test_detects_real_pdf(tmp_path, pdf_bytes):
    assert detect_kind("informe.PDF", write(tmp_path, "a", pdf_bytes)) == ("pdf", "application/pdf")


def test_rejects_pdf_extension_with_other_content(tmp_path):
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("x.txt", "hola")
    with pytest.raises(UploadRejectedError, match="no es un PDF"):
        detect_kind("falso.pdf", write(tmp_path, "a", buf.getvalue()))


def test_rejects_text_extension_with_binary_content(tmp_path, pdf_bytes):
    with pytest.raises(UploadRejectedError):
        detect_kind("notas.txt", write(tmp_path, "a", pdf_bytes))


def test_rejects_text_with_nul_bytes(tmp_path):
    with pytest.raises(UploadRejectedError):
        detect_kind("notas.txt", write(tmp_path, "a", b"hola\x00mundo"))


def test_accepts_utf8_markdown(tmp_path, markdown_bytes):
    assert detect_kind("p.md", write(tmp_path, "a", markdown_bytes))[0] == "markdown"


def test_rejects_unsupported_extension(tmp_path):
    with pytest.raises(UploadRejectedError, match="no admitido"):
        detect_kind("macro.docm", write(tmp_path, "a", b"PK\x03\x04"))


def test_rejects_empty_file(tmp_path):
    with pytest.raises(UploadRejectedError, match="vacío"):
        detect_kind("vacio.txt", write(tmp_path, "a", b""))


# --- Extraction ---------------------------------------------------------------------


def test_pdf_extraction_keeps_page_numbers_and_toc_sections(tmp_path, pdf_bytes):
    result = extract("pdf", write(tmp_path, "a", pdf_bytes))
    assert result.page_count == 3
    pages = {u.page: u for u in result.units}
    assert "ZORVATEK-07" in pages[2].text
    assert pages[2].section_path == "Solicitud de acceso"
    assert not result.warnings


def test_pdf_without_text_produces_warning(tmp_path):
    result = extract("pdf", write(tmp_path, "a", build_pdf(["", ""])))
    assert result.units == []
    assert result.warnings


def test_markdown_extraction_builds_section_paths(tmp_path, markdown_bytes):
    result = extract("markdown", write(tmp_path, "a", markdown_bytes))
    paths = [u.section_path for u in result.units]
    assert "Procedimiento sintético de revisión de seguridad > Pasos > Ejecución" in paths
    ejecucion = next(u for u in result.units if u.section_path.endswith("Ejecución"))
    assert "QUILLBERRY" in ejecucion.text
    assert all(u.page is None for u in result.units)


def test_markdown_headings_inside_code_fences_are_not_sections(tmp_path):
    data = "# Uno\n\n```\n# no es título\n```\n\ntexto\n".encode()
    result = extract("markdown", write(tmp_path, "a", data))
    assert [u.section_path for u in result.units] == ["Uno"]


def test_control_characters_are_removed_from_extracted_text(tmp_path):
    data = "# Título\x02 raro\n\nTexto\x03 con\x07 control\ty tab.\n".encode()
    result = extract("markdown", write(tmp_path, "a", data))
    assert result.units == [Unit(None, "Título raro", "Texto con control\ty tab.")]


def test_text_extraction(tmp_path):
    result = extract("text", write(tmp_path, "a", "Línea con tilde.\n".encode()))
    assert result.units == [Unit(page=None, section_path="", text="Línea con tilde.")]


# --- Chunking -------------------------------------------------------------------------


def test_chunks_respect_units_and_size():
    para = "Frase de prueba con contenido suficiente. " * 10
    units = [Unit(page=1, section_path="A", text="\n\n".join([para] * 6)), Unit(2, "B", "corto")]
    chunks = chunk_units(units, target_chars=800, max_chars=1200)
    assert all(len(c.text) <= 1200 for c in chunks)
    assert {c.page for c in chunks} == {1, 2}
    assert chunks[-1].text == "corto"
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))


def test_very_long_paragraph_is_split():
    units = [Unit(None, "", "palabra " * 1000)]
    chunks = chunk_units(units, target_chars=500, max_chars=700)
    assert len(chunks) > 1
    assert all(len(c.text) <= 700 for c in chunks)
