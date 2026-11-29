"""Upload validation by content (magic bytes), never by extension alone."""

from __future__ import annotations

from pathlib import Path

from nexo.ingestion import textformats
from nexo.ingestion.docx import DOCX_MIME, DocxRejectedError, validate_container
from nexo.ingestion.office import PPTX_MIME, XLSX_MIME

# Extension -> declared kind. Only formats with an extractor are accepted.
ALLOWED_EXTENSIONS = {
    ".pdf": "pdf",
    ".md": "markdown",
    ".markdown": "markdown",
    ".txt": "text",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".pptx": "pptx",
    ".csv": "csv",
    ".json": "json",
    ".eml": "eml",
}
MIME_TYPES = {
    "pdf": "application/pdf",
    "markdown": "text/markdown",
    "text": "text/plain",
    "docx": DOCX_MIME,
    "xlsx": XLSX_MIME,
    "pptx": PPTX_MIME,
    "csv": "text/csv",
    "json": "application/json",
    "eml": "message/rfc822",
}
# Office Open XML packages: kind -> (main part, message when the content does not match).
OOXML = {
    "docx": ("word/document.xml", "El fichero tiene extensión .docx pero no es un documento Word."),
    "xlsx": (
        "xl/workbook.xml",
        "El fichero tiene extensión .xlsx pero no es una hoja de cálculo de Excel.",
    ),
    "pptx": (
        "ppt/presentation.xml",
        "El fichero tiene extensión .pptx pero no es una presentación de PowerPoint.",
    ),
}

# Signatures of binary formats that must never be accepted as text.
_BINARY_SIGNATURES = (
    b"%PDF-",
    b"PK\x03\x04",  # ZIP / Office Open XML
    b"\xd0\xcf\x11\xe0",  # OLE2 (legacy Office, may contain macros)
    b"\x7fELF",
    b"MZ",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"GIF8",
    b"\x1f\x8b",  # gzip
    b"Rar!",
    b"7z\xbc\xaf",
)


class UploadRejectedError(ValueError):
    """Rejected upload. The message is shown to the user and never contains paths."""


def detect_kind(filename: str, path: Path) -> tuple[str, str]:
    """Return (kind, mime) if the content matches an allowed type for the extension."""
    ext = Path(filename).suffix.lower()
    declared = ALLOWED_EXTENSIONS.get(ext)
    if declared is None:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise UploadRejectedError(
            f"Formato no admitido ({ext or 'sin extensión'}). Admitidos: {allowed}."
        )
    size = path.stat().st_size
    if size == 0:
        raise UploadRejectedError("El fichero está vacío.")
    with path.open("rb") as fh:
        head = fh.read(1024)

    if declared in OOXML:
        required, mismatch = OOXML[declared]
        if not head.startswith(b"PK\x03\x04"):
            raise UploadRejectedError(mismatch)
        try:
            validate_container(path, required, mismatch)
        except DocxRejectedError as exc:
            raise UploadRejectedError(str(exc)) from exc
        return declared, MIME_TYPES[declared]

    if declared == "pdf":
        if b"%PDF-" not in head:
            raise UploadRejectedError("El fichero tiene extensión .pdf pero no es un PDF.")
        return "pdf", MIME_TYPES["pdf"]

    if head.startswith(_BINARY_SIGNATURES):
        raise UploadRejectedError(
            "El fichero tiene extensión de texto pero su contenido es binario."
        )
    data = path.read_bytes()
    if b"\x00" in data:
        raise UploadRejectedError("El fichero de texto contiene datos binarios.")
    if declared == "eml":  # e-mail may use any charset: the parser decodes it
        if not textformats.looks_like_email(data[:16384]):
            raise UploadRejectedError("El fichero .eml no parece un correo electrónico.")
        return "eml", MIME_TYPES["eml"]
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise UploadRejectedError("El fichero de texto debe estar codificado en UTF-8.") from exc
    if declared == "json":
        try:
            textformats.load_json(data.decode("utf-8-sig"))
        except textformats.TextFormatError as exc:
            raise UploadRejectedError(str(exc)) from exc
    return declared, MIME_TYPES[declared]
