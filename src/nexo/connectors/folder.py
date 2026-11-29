"""Local folder connector: WSL paths or Windows drives mounted under /mnt."""

from __future__ import annotations

import os
from pathlib import Path
from typing import BinaryIO

from nexo.connectors.base import ConnectorError, Listing, SourceFile
from nexo.ingestion.validation import ALLOWED_EXTENSIONS

MAX_FILES = 2000
MAX_DEPTH = 8
SKIP_DIRS = {"node_modules", "__pycache__", "$RECYCLE.BIN", "System Volume Information"}


def _hidden(name: str) -> bool:
    # Hidden files, Office lock files (~$x.docx) and editor temporaries.
    return name.startswith((".", "~$", "~")) or name.endswith(("~", ".tmp"))


class FolderConnector:
    kind = "folder"
    label = "Carpeta local"

    def __init__(self, forbidden: list[Path]) -> None:
        self.forbidden = [p.resolve() for p in forbidden]

    def validate(self, location: str) -> str:
        raw = (location or "").strip()
        path = Path(raw)
        if not raw or not path.is_absolute():
            raise ConnectorError(
                "Indica la ruta completa de la carpeta (p. ej. /mnt/c/Clientes/A)."
            )
        if not path.is_dir():
            raise ConnectorError("La carpeta no existe o no es accesible.")
        resolved = path.resolve()
        for forbidden in self.forbidden:
            if (
                resolved == forbidden
                or forbidden in resolved.parents
                or resolved in forbidden.parents
            ):
                raise ConnectorError(
                    "No se puede sincronizar el directorio de datos de NEXO "
                    "ni una carpeta que lo contenga."
                )
        if resolved == Path("/") or resolved == Path.home().resolve():
            raise ConnectorError("Elige una carpeta concreta, no la raíz ni la carpeta personal.")
        return str(resolved)

    def list(self, location: str) -> Listing:
        root = Path(self.validate(location))
        listing = Listing()
        for current, dirs, files in os.walk(root, followlinks=False):
            here = Path(current)
            depth = len(here.relative_to(root).parts)
            dirs[:] = sorted(
                d for d in dirs if not _hidden(d) and d not in SKIP_DIRS and depth < MAX_DEPTH
            )
            for name in sorted(files):
                if _hidden(name):
                    continue
                path = here / name
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(root).as_posix()
                if path.suffix.lower() not in ALLOWED_EXTENSIONS:
                    listing.ignored.append(rel)
                    continue
                if len(listing.files) >= MAX_FILES:
                    listing.truncated = True
                    return listing
                listing.files.append(SourceFile(rel, path.stat().st_size))
        return listing

    def open(self, location: str, item: SourceFile) -> BinaryIO:
        root = Path(location)
        path = (root / item.rel_path).resolve()
        if root.resolve() not in path.parents or path.is_symlink():
            raise ConnectorError("Ruta no permitida.")
        return path.open("rb")
