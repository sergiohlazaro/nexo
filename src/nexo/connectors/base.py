"""Connector extension point."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import BinaryIO, Protocol


class ConnectorError(ValueError):
    """Invalid source configuration. Safe to show."""


@dataclass(frozen=True)
class SourceFile:
    rel_path: str  # POSIX, relative to the source; identifies the file across syncs
    size: int

    @property
    def name(self) -> str:
        return self.rel_path.rsplit("/", 1)[-1]


@dataclass
class Listing:
    files: list[SourceFile] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)  # unsupported formats, too large…
    truncated: bool = False


class Connector(Protocol):
    kind: str
    label: str

    def validate(self, location: str) -> str:
        """Return the normalised location or raise ConnectorError."""

    def list(self, location: str) -> Listing: ...

    def open(self, location: str, item: SourceFile) -> AbstractContextManager[BinaryIO]: ...


def iter_kinds() -> Iterator[str]:
    from nexo.connectors.registry import CONNECTORS

    yield from CONNECTORS
