"""Text extraction per format. Pure functions `path -> ExtractedDocument` so they can
later move to an isolated process or container (ADR 0013).

Locations are only recorded when reliable: PDF page numbers come from the file; PDF
sections come from its outline (bookmarks); Markdown sections from its headings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import pymupdf
from markdown_it import MarkdownIt

from nexo.ingestion import docx, office, textformats
from nexo.ingestion.ocr import OcrOptions

MAX_PDF_PAGES = 2000
# C0 control characters except tab, newline and carriage return. They carry no meaning in
# text and some are used internally as highlight markers by the search.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class ExtractionError(Exception):
    """Extraction failure. The message is safe to show (no paths, no content)."""


@dataclass(frozen=True)
class Unit:
    """A structural unit of text: one PDF page or one Markdown section."""

    page: int | None
    section_path: str
    text: str


@dataclass
class ExtractedDocument:
    units: list[Unit]
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


def extract(kind: str, path: Path, ocr: OcrOptions | None = None) -> ExtractedDocument:
    result = _extract_pdf(path, ocr) if kind == "pdf" else _extract_raw(kind, path)
    units = []
    for unit in result.units:
        text = _CONTROL.sub("", unit.text).strip()
        if text:
            units.append(replace(unit, text=text, section_path=_CONTROL.sub("", unit.section_path)))
    result.units = units
    return result


def _extract_raw(kind: str, path: Path) -> ExtractedDocument:
    if kind == "pdf":
        return _extract_pdf(path)
    if kind == "docx":
        return _extract_docx(path)
    if kind in ("xlsx", "pptx", "eml"):
        return _extract_other(kind, path)
    text = path.read_bytes().decode("utf-8-sig")
    if kind in ("csv", "json"):
        return _extract_structured_text(kind, text)
    if kind == "markdown":
        return _extract_markdown(text)
    if kind == "text":
        stripped = text.strip()
        return ExtractedDocument(units=[Unit(None, "", stripped)] if stripped else [])
    raise ExtractionError("Formato sin extractor.")


def _extract_other(kind: str, path: Path) -> ExtractedDocument:
    try:
        if kind == "xlsx":
            sheets, warnings = office.xlsx_sheets(path)
            units = [Unit(None, f"Hoja: {name}", text) for name, text in sheets]
            empty = "La hoja de cálculo no contiene datos."
        elif kind == "pptx":
            slides = office.pptx_slides(path)
            units = [Unit(None, f"Diapositiva {n}: {title}", text) for n, title, text in slides]
            warnings, empty = [], "La presentación no contiene texto."
        else:
            parts, warnings = textformats.eml_units(path.read_bytes())
            units = [Unit(None, section, text) for section, text in parts]
            empty = "El correo no contiene texto."
    except office.OfficeReadError as exc:
        raise ExtractionError(str(exc)) from exc
    result = ExtractedDocument(units=units, warnings=list(warnings))
    if not units:
        result.warnings.append(empty)
    return result


def _extract_structured_text(kind: str, text: str) -> ExtractedDocument:
    try:
        if kind == "csv":
            parts, warnings = textformats.csv_units(text)
        else:
            parts, warnings = textformats.json_units(text), []
    except textformats.TextFormatError as exc:
        raise ExtractionError(str(exc)) from exc
    return ExtractedDocument(units=[Unit(None, s, t) for s, t in parts], warnings=warnings)


def _extract_docx(path: Path) -> ExtractedDocument:
    try:
        sections = docx.extract_sections(path)
    except docx.DocxReadError as exc:
        raise ExtractionError(str(exc)) from exc
    result = ExtractedDocument(units=[Unit(None, sp, text) for sp, text in sections])
    if not result.units:
        result.warnings.append("El documento Word no contiene texto.")
    return result


def _extract_pdf(path: Path, ocr: OcrOptions | None = None) -> ExtractedDocument:
    try:
        doc = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise ExtractionError("No se ha podido abrir el PDF: está dañado o no es válido.") from exc
    try:
        if doc.needs_pass:
            raise ExtractionError("El PDF está protegido con contraseña.")
        if doc.page_count == 0:
            raise ExtractionError("El PDF no contiene páginas válidas: puede estar dañado.")
        if doc.page_count > MAX_PDF_PAGES:
            raise ExtractionError(f"El PDF supera el máximo de {MAX_PDF_PAGES} páginas.")
        sections = _pdf_sections(doc)
        units = []
        ocr_pages = ocr_skipped = 0
        for index in range(doc.page_count):
            page = doc.load_page(index)
            text = page.get_text("text").strip()
            if not text and ocr is not None and _has_images(page):
                if ocr_pages < ocr.max_pages:
                    text = _ocr_page(page, ocr)
                    ocr_pages += 1
                else:
                    ocr_skipped += 1
            if text:
                units.append(Unit(index + 1, sections.get(index + 1, ""), text))
        result = ExtractedDocument(units=units, page_count=doc.page_count)
        if ocr_pages:
            result.warnings.append(
                f"Texto obtenido por OCR en {ocr_pages} página{'s' if ocr_pages != 1 else ''}: "
                "puede contener errores de reconocimiento."
            )
        if ocr_skipped:
            result.warnings.append(
                f"{ocr_skipped} páginas escaneadas no se han reconocido (límite de "
                f"{ocr.max_pages if ocr else 0} páginas por documento)."
            )
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("No se ha podido leer el contenido del PDF.") from exc
    finally:
        doc.close()
    if not units:
        result.warnings.append(
            "No se ha extraído texto. Puede ser un PDF escaneado y el OCR no está disponible."
            if ocr is None
            else "No se ha extraído texto ni con OCR."
        )
    return result


def _has_images(page: pymupdf.Page) -> bool:
    return bool(page.get_images(full=False))


def _ocr_page(page: pymupdf.Page, ocr: OcrOptions) -> str:
    try:
        textpage = page.get_textpage_ocr(
            language=ocr.language, dpi=ocr.dpi, full=True, tessdata=ocr.tessdata
        )
        return page.get_text("text", textpage=textpage).strip()
    except Exception:  # OCR is best effort: the page simply stays without text
        return ""


def _pdf_sections(doc: pymupdf.Document) -> dict[int, str]:
    """Map page number -> outline path of the last bookmark starting at or before it."""
    toc = [entry for entry in doc.get_toc(simple=True) if entry[2] >= 1]
    if not toc:
        return {}
    toc.sort(key=lambda entry: entry[2])
    sections: dict[int, str] = {}
    stack: list[str] = []
    pointer = 0
    current = ""
    for page in range(1, doc.page_count + 1):
        while pointer < len(toc) and toc[pointer][2] <= page:
            level, title, _ = toc[pointer]
            stack = [*stack[: max(level - 1, 0)], title.strip()]
            current = " > ".join(stack)
            pointer += 1
        sections[page] = current
    return sections


def _extract_markdown(text: str) -> ExtractedDocument:
    lines = text.splitlines()
    tokens = MarkdownIt("commonmark").parse(text)
    headings: list[tuple[int, int, str]] = []  # (line, level, title)
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.map:
            level = int(token.tag[1])
            title = tokens[i + 1].content.strip() if i + 1 < len(tokens) else ""
            headings.append((token.map[0], level, title))

    units: list[Unit] = []
    preamble_end = headings[0][0] if headings else len(lines)
    preamble = "\n".join(lines[:preamble_end]).strip()
    if preamble:
        units.append(Unit(None, "", preamble))
    stack: list[tuple[int, str]] = []
    for idx, (line, level, title) in enumerate(headings):
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        end = headings[idx + 1][0] if idx + 1 < len(headings) else len(lines)
        body = "\n".join(lines[line + 1 : end]).strip()
        if body:
            units.append(Unit(None, " > ".join(t for _, t in stack), body))
    return ExtractedDocument(units=units)
