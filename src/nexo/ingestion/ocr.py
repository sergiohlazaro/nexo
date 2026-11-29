"""Optional OCR of scanned PDF pages with Tesseract, through PyMuPDF (criterion 7.2).

Runs wherever extraction runs, i.e. inside the bubblewrap sandbox: only the language data
under /usr/share is needed, no extra process and no network.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class OcrOptions:
    language: str
    tessdata: str
    max_pages: int = 50
    dpi: int = 200


def tessdata_dir(language: str) -> str | None:
    """Directory holding `<language>.traineddata`, or None if Tesseract data is missing."""
    candidates = [os.environ.get("TESSDATA_PREFIX", "")]
    candidates += sorted(glob.glob("/usr/share/tesseract-ocr/*/tessdata"), reverse=True)
    candidates += ["/usr/share/tessdata"]
    for folder in candidates:
        if folder and all(
            os.path.isfile(os.path.join(folder, f"{lang}.traineddata"))
            for lang in language.split("+")
        ):
            return folder
    return None


def options_for(mode: str, language: str, max_pages: int) -> OcrOptions | None:
    if mode == "off":
        return None
    folder = tessdata_dir(language)
    return OcrOptions(language, folder, max_pages) if folder else None
