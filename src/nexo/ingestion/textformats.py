"""CSV, JSON and e-mail (.eml) extraction. Only text is read: e-mail attachments are
listed by name and never opened; HTML bodies are reduced to text (scripts and styles
dropped)."""

from __future__ import annotations

import csv
import io
import json
import re
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
from typing import Any

MAX_CSV_ROWS = 100_000
CSV_ROWS_PER_UNIT = 40
MAX_JSON_DEPTH = 40
JSON_LINES_PER_UNIT = 80
MAX_HEADER = 300
EML_HEADER = re.compile(
    rb"^(from|to|subject|date|received|message-id|mime-version|return-path):",
    re.IGNORECASE | re.MULTILINE,
)


class TextFormatError(ValueError):
    """Content problem. Safe to show."""


# --- CSV --------------------------------------------------------------------------------


def csv_units(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Rows rendered as 'header: value · header: value', grouped in blocks."""
    sample = text[:8192]
    try:
        dialect: Any = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    warnings: list[str] = []
    try:
        header = [h.strip() for h in next(reader, [])]
    except csv.Error as exc:
        raise TextFormatError("El CSV no es válido.") from exc
    units, block, first = [], [], 2
    try:
        for number, row in enumerate(reader, start=2):
            if number - 1 > MAX_CSV_ROWS:
                warnings.append(f"El CSV supera {MAX_CSV_ROWS} filas; el resto no se analiza.")
                break
            cells = [c.strip() for c in row]
            if not any(cells):
                continue
            pairs = [
                f"{header[i] if i < len(header) and header[i] else f'columna {i + 1}'}: {v}"
                for i, v in enumerate(cells)
                if v
            ]
            block.append(" · ".join(pairs))
            if len(block) == CSV_ROWS_PER_UNIT:
                units.append((f"Filas {first}–{number}", "\n".join(block)))
                block, first = [], number + 1
    except csv.Error as exc:
        raise TextFormatError("El CSV no es válido.") from exc
    if block:
        units.append((f"Filas {first}–{first + len(block) - 1}", "\n".join(block)))
    if not units and header:
        units.append(("", " | ".join(header)))
    return units, warnings


# --- JSON -------------------------------------------------------------------------------


def _depth(value: Any, level: int = 1) -> int:
    if level > MAX_JSON_DEPTH:
        return level
    if isinstance(value, dict):
        return max([_depth(v, level + 1) for v in value.values()] or [level])
    if isinstance(value, list):
        return max([_depth(v, level + 1) for v in value] or [level])
    return level


def load_json(text: str) -> Any:
    try:
        value = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as exc:
        raise TextFormatError("El fichero JSON no es válido.") from exc
    if _depth(value) > MAX_JSON_DEPTH:
        raise TextFormatError(
            f"El fichero JSON tiene más de {MAX_JSON_DEPTH} niveles de anidación."
        )
    return value


def _flatten(value: Any, path: str, out: list[str]) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _flatten(item, f"{path}.{key}" if path else str(key), out)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _flatten(item, f"{path}[{i}]", out)
    else:
        shown = (
            "nulo"
            if value is None
            else str(value).lower()
            if isinstance(value, bool)
            else str(value)
        )
        out.append(f"{path or 'valor'}: {shown}")


def json_units(text: str) -> list[tuple[str, str]]:
    value = load_json(text)
    groups: list[tuple[str, Any]] = (
        [(str(k), {k: v}) for k, v in value.items()] if isinstance(value, dict) else [("", value)]
    )
    units = []
    for section, part in groups:
        lines: list[str] = []
        _flatten(part, "", lines)
        for start in range(0, len(lines), JSON_LINES_PER_UNIT):
            units.append((section, "\n".join(lines[start : start + JSON_LINES_PER_UNIT])))
    return units


# --- E-mail -----------------------------------------------------------------------------


def looks_like_email(head: bytes) -> bool:
    return EML_HEADER.search(head.split(b"\n\n", 1)[0].replace(b"\r", b"")) is not None


class _HtmlText(HTMLParser):
    BLOCK = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):  # type: ignore[no-untyped-def]
        if tag in ("script", "style", "head", "title"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):  # type: ignore[no-untyped-def]
        if tag in ("script", "style", "head", "title"):
            self.skip = max(self.skip - 1, 0)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):  # type: ignore[no-untyped-def]
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _HtmlText()
    parser.feed(html)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
    return "\n".join(line for line in lines if line)


def eml_units(data: bytes) -> tuple[list[tuple[str, str]], list[str]]:
    msg = BytesParser(policy=policy.default).parsebytes(data)
    labels = (
        ("From", "De"),
        ("To", "Para"),
        ("Cc", "CC"),
        ("Date", "Fecha"),
        ("Subject", "Asunto"),
    )
    header_lines = []
    for name, label in labels:
        try:
            value = msg.get(name)
        except Exception:  # malformed header
            value = None
        if value:
            header_lines.append(f"{label}: {' '.join(str(value).split())[:MAX_HEADER]}")
    units = [("Cabecera", "\n".join(header_lines))] if header_lines else []
    body = msg.get_body(preferencelist=("plain", "html"))
    if body is not None:
        try:
            content = body.get_content()
        except (LookupError, UnicodeError):
            content = body.get_payload(decode=True).decode("utf-8", errors="replace")
        if body.get_content_subtype() == "html":
            content = html_to_text(content)
        if str(content).strip():
            units.append(("Mensaje", str(content).strip()))
    warnings = []
    for part in msg.iter_attachments():
        name = part.get_filename() or "sin nombre"
        warnings.append(f"Adjunto no analizado: {' '.join(name.split())[:120]}")
    return units, warnings
