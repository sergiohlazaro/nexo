from __future__ import annotations

from nexo.config import Settings
from nexo.connectors.base import Connector
from nexo.connectors.folder import FolderConnector

CONNECTORS = ("folder",)


def get(kind: str, settings: Settings) -> Connector:
    if kind == "folder":
        return FolderConnector(forbidden=[settings.data_dir])
    raise KeyError(kind)
