"""DOCX support without python-docx: the ZIP container is checked by NEXO and the XML
is parsed with defusedxml (no DTDs, no entities, no external resources).

Only text is read: macros, embedded objects and media are never opened.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from xml.etree.ElementTree import Element  # type only; parsing always uses defusedxml

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

MAX_ENTRIES = 1000
MAX_TOTAL_UNCOMPRESSED = 200 * 1024 * 1024
MAX_ENTRY_RATIO = 100
RATIO_CHECK_MIN_BYTES = 10 * 1024 * 1024  # small, very repetitive XML is normal
MAX_XML_BYTES = 50 * 1024 * 1024


class DocxRejectedError(ValueError):
    """Container problem detected before storing the file. Safe to show."""


class DocxReadError(Exception):
    """Problem while reading the content. Safe to show."""


def validate_container(
    path: Path,
    required: str = "word/document.xml",
    mismatch: str = "El fichero tiene extensión .docx pero no es un documento Word.",
) -> None:
    """Reject anything that is not a plain, reasonably sized Office Open XML package
    (Word by default; also used for Excel and PowerPoint)."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocxRejectedError(mismatch) from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            raise DocxRejectedError("El documento contiene demasiados ficheros internos.")
        names = {info.filename for info in infos}
        if required not in names or "[Content_Types].xml" not in names:
            raise DocxRejectedError(mismatch)
        total = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise DocxRejectedError("El documento está cifrado o protegido con contraseña.")
            total += info.file_size
            ratio = info.file_size / max(info.compress_size, 1)
            if info.file_size > RATIO_CHECK_MIN_BYTES and ratio > MAX_ENTRY_RATIO:
                raise DocxRejectedError(
                    "El documento supera el límite de descompresión (posible bomba ZIP)."
                )
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise DocxRejectedError(
                "El documento supera el límite de descompresión (posible bomba ZIP)."
            )
        content_types = _read(zf, "[Content_Types].xml", DocxRejectedError).lower()
        if "macroenabled" in content_types or any(
            n.lower().endswith("vbaproject.bin") for n in names
        ):
            raise DocxRejectedError("Los documentos con macros no están permitidos.")


def _read(zf: zipfile.ZipFile, name: str, error: type[Exception]) -> str:
    with zf.open(name) as fh:
        data = fh.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES:
        raise error("El contenido del documento es demasiado grande.")
    return data.decode("utf-8", errors="replace")


def _parse(xml: str) -> Element:
    try:
        return fromstring(xml, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise DocxReadError(
            "El documento contiene construcciones XML no permitidas (DTD o entidades)."
        ) from exc
    except Exception as exc:  # malformed XML (ParseError) and similar
        raise DocxReadError("No se ha podido leer el contenido del documento Word.") from exc


def _heading_styles(zf: zipfile.ZipFile) -> dict[str, int]:
    """styleId -> heading level (1-based), from names ("heading 1", "Title") or outline level."""
    if "word/styles.xml" not in zf.namelist():
        return {}
    root = _parse(_read(zf, "word/styles.xml", DocxReadError))
    levels: dict[str, int] = {}
    for style in root.iter(f"{W}style"):
        style_id = style.get(f"{W}styleId") or ""
        name_el = style.find(f"{W}name")
        name = (name_el.get(f"{W}val") if name_el is not None else "") or ""
        name = name.strip().lower()
        outline = style.find(f"{W}pPr/{W}outlineLvl")
        if name.startswith("heading ") and name[8:].isdigit():
            levels[style_id] = int(name[8:])
        elif name == "title":
            levels[style_id] = 1
        elif outline is not None and (outline.get(f"{W}val") or "").isdigit():
            levels[style_id] = int(outline.get(f"{W}val") or "0") + 1
    return levels


def _paragraph_text(p: Element) -> str:
    parts: list[str] = []
    for node in p.iter():
        if node.tag == f"{W}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{W}tab":
            parts.append("\t")
        elif node.tag in (f"{W}br", f"{W}cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _paragraph_level(p: Element, styles: dict[str, int]) -> int | None:
    ppr = p.find(f"{W}pPr")
    if ppr is None:
        return None
    outline = ppr.find(f"{W}outlineLvl")
    if outline is not None and (outline.get(f"{W}val") or "").isdigit():
        level = int(outline.get(f"{W}val") or "0")
        return level + 1 if level < 9 else None  # 9 = body text
    style = ppr.find(f"{W}pStyle")
    if style is not None:
        return styles.get(style.get(f"{W}val") or "")
    return None


def _table_lines(tbl: Element) -> list[str]:
    lines = []
    for row in tbl.iter(f"{W}tr"):
        cells = [
            " ".join(t for t in (_paragraph_text(p) for p in cell.iter(f"{W}p")) if t)
            for cell in row.findall(f"{W}tc")
        ]
        if any(cells):
            lines.append(" | ".join(cells))
    return lines


def extract_sections(path: Path) -> list[tuple[str, str]]:
    """Return (section_path, text) pairs in document order."""
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DocxReadError("No se ha podido abrir el documento Word.") from exc
    with zf:
        styles = _heading_styles(zf)
        root = _parse(_read(zf, "word/document.xml", DocxReadError))
    body = root.find(f"{W}body")
    if body is None:
        return []

    sections: list[tuple[str, list[str]]] = [("", [])]
    stack: list[tuple[int, str]] = []
    for element in body:
        if element.tag == f"{W}p":
            text = _paragraph_text(element)
            level = _paragraph_level(element, styles)
            if level is not None and text:
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, text))
                sections.append((" > ".join(t for _, t in stack), []))
            elif text:
                sections[-1][1].append(text)
        elif element.tag == f"{W}tbl":
            sections[-1][1].extend(_table_lines(element))
    return [(path_, "\n\n".join(lines)) for path_, lines in sections if lines]
