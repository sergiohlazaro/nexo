"""Excel (.xlsx) and PowerPoint (.pptx) text extraction without third-party Office
libraries. The container is validated by `docx.validate_container` before storing; the XML
is parsed with defusedxml. Formulas, macros, embedded objects and media are never opened:
only cell values and slide text are read.
"""

from __future__ import annotations

import posixpath
import zipfile
from pathlib import Path
from xml.etree.ElementTree import Element  # type only; parsing always uses defusedxml

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from nexo.ingestion.docx import MAX_XML_BYTES

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MAX_ROWS = 20_000
MAX_SLIDES = 1_000


class OfficeReadError(Exception):
    """Problem while reading the content. Safe to show."""


def _xml(zf: zipfile.ZipFile, name: str) -> Element:
    try:
        with zf.open(name) as fh:
            data = fh.read(MAX_XML_BYTES + 1)
    except KeyError as exc:
        raise OfficeReadError("Falta una parte interna del documento.") from exc
    if len(data) > MAX_XML_BYTES:
        raise OfficeReadError("El contenido del documento es demasiado grande.")
    try:
        return fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise OfficeReadError(
            "El documento contiene construcciones XML no permitidas (DTD o entidades)."
        ) from exc
    except Exception as exc:
        raise OfficeReadError("No se ha podido leer el contenido del documento.") from exc


def _open(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise OfficeReadError("No se ha podido abrir el documento.") from exc


def _targets(zf: zipfile.ZipFile, rels_name: str, base_dir: str) -> dict[str, str]:
    """Relationship id -> part name inside the package (never outside it)."""
    if rels_name not in zf.namelist():
        return {}
    out = {}
    for rel in _xml(zf, rels_name).iter(f"{PR}Relationship"):
        target = rel.get("Target") or ""
        if rel.get("TargetMode") == "External" or not target:
            continue
        part = posixpath.normpath(
            target.lstrip("/") if target.startswith("/") else posixpath.join(base_dir, target)
        )
        if not part.startswith(".."):
            out[rel.get("Id") or ""] = part
    return out


def _text_of(node: Element, tag: str) -> str:
    return "".join(t.text or "" for t in node.iter(tag))


# --- Excel ------------------------------------------------------------------------------


def _cell_value(cell: Element, shared: list[str]) -> str:
    kind = cell.get("t")
    if kind == "inlineStr":
        return _text_of(cell, f"{S}t").strip()
    value = cell.find(f"{S}v")
    raw = (value.text or "") if value is not None else ""
    if kind == "s":
        try:
            return shared[int(raw)].strip()
        except (ValueError, IndexError):
            return ""
    if kind == "b":
        return "VERDADERO" if raw == "1" else "FALSO"
    return raw.strip()


def xlsx_sheets(path: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Return ([(sheet name, rows as 'a | b | c' lines)], warnings)."""
    warnings: list[str] = []
    with _open(path) as zf:
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            shared = [
                _text_of(si, f"{S}t") for si in _xml(zf, "xl/sharedStrings.xml").iter(f"{S}si")
            ]
        targets = _targets(zf, "xl/_rels/workbook.xml.rels", "xl")
        workbook = _xml(zf, "xl/workbook.xml")
        out = []
        for sheet in workbook.iter(f"{S}sheet"):
            name = (sheet.get("name") or "Hoja").strip()
            part = targets.get(sheet.get(f"{R}id") or "")
            if not part or part not in zf.namelist():
                continue
            lines = []
            for count, row in enumerate(_xml(zf, part).iter(f"{S}row")):
                if count >= MAX_ROWS:
                    warnings.append(
                        f"La hoja «{name}» supera {MAX_ROWS} filas; el resto no se analiza."
                    )
                    break
                cells = [_cell_value(c, shared) for c in row.findall(f"{S}c")]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    lines.append(" | ".join(cells))
            if lines:
                out.append((name, "\n".join(lines)))
    return out, warnings


# --- PowerPoint -------------------------------------------------------------------------


def pptx_slides(path: Path) -> list[tuple[int, str, str]]:
    """Return [(slide number, title, text)] in presentation order."""
    with _open(path) as zf:
        targets = _targets(zf, "ppt/_rels/presentation.xml.rels", "ppt")
        presentation = _xml(zf, "ppt/presentation.xml")
        out = []
        for number, sld in enumerate(presentation.iter(f"{P}sldId"), start=1):
            if number > MAX_SLIDES:
                break
            part = targets.get(sld.get(f"{R}id") or "")
            if not part or part not in zf.namelist():
                continue
            paragraphs = [
                " ".join(_text_of(p, f"{A}t").split()) for p in _xml(zf, part).iter(f"{A}p")
            ]
            paragraphs = [p for p in paragraphs if p]
            if paragraphs:
                out.append((number, paragraphs[0][:120], "\n".join(paragraphs)))
    return out
