"""OCR of scanned PDFs (criterion 7.2)."""

import shutil
from dataclasses import replace

import pytest

from conftest import build_scanned_pdf
from nexo.ingestion import sandbox
from nexo.ingestion.extractors import extract
from nexo.ingestion.ocr import options_for, tessdata_dir

needs_tesseract = pytest.mark.skipif(
    tessdata_dir("spa") is None, reason="Tesseract (spa) no instalado"
)
LINES = ["Procedimiento de copias: el Equipo de Sistemas", "revisa la copia cada lunes. ORCA-12."]


@pytest.fixture
def scanned(tmp_path):
    path = tmp_path / "escaneado.pdf"
    path.write_bytes(build_scanned_pdf(LINES))
    return path


def test_without_ocr_a_scan_has_no_text_and_a_warning(scanned):
    result = extract("pdf", scanned)
    assert result.units == []
    assert "OCR no está disponible" in result.warnings[0]


@needs_tesseract
def test_ocr_recovers_the_text_of_a_scan(scanned):
    result = extract("pdf", scanned, options_for("auto", "spa", 50))
    assert "ORCA-12" in result.units[0].text and result.units[0].page == 1
    assert any("OCR" in w for w in result.warnings)


@needs_tesseract
def test_ocr_page_limit(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    single = pymupdf.open(stream=build_scanned_pdf(LINES), filetype="pdf")
    for _ in range(3):
        doc.insert_pdf(single)
    path = tmp_path / "tres.pdf"
    path.write_bytes(doc.tobytes())
    result = extract("pdf", path, options_for("auto", "spa", 2))
    assert len(result.units) == 2
    assert any("límite" in w for w in result.warnings)


@needs_tesseract
@pytest.mark.skipif(shutil.which("bwrap") is None, reason="bubblewrap no instalado")
def test_ocr_runs_inside_the_sandbox(scanned, settings):
    isolated = replace(settings, parser_sandbox="required", ocr="auto")
    result = sandbox.run_extraction("pdf", scanned, isolated)
    assert "ORCA-12" in result.units[0].text


def test_ocr_off_is_respected(scanned, settings):
    result = sandbox.run_extraction("pdf", scanned, replace(settings, ocr="off"))
    assert result.units == []
