"""Access to the global database and to per-workspace databases.

`WorkspaceStore` is the only component that turns a workspace identifier into a file
path, and it only accepts canonical UUIDs, so no user input ever reaches the
filesystem. Authorization is not decided here: see `nexo.services.access`.
"""

from __future__ import annotations

import re
import shutil
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from nexo.config import Settings
from nexo.storage import migrations
from nexo.storage.db import make_engine, utcnow
from nexo.storage.workspace_models import WorkspaceMeta

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class WorkspaceNotFoundError(LookupError):
    pass


class WorkspaceNeedsMigrationError(RuntimeError):
    pass


class GlobalStore:
    def __init__(self, settings: Settings) -> None:
        self.path = settings.global_db_path
        self.engine: Engine = make_engine(self.path)
        self.session_factory = sessionmaker(self.engine, expire_on_commit=False)

    def upgrade(self) -> None:
        migrations.upgrade(self.engine, "global")
        self.path.chmod(0o600)

    def is_current(self) -> bool:
        return migrations.current_revision(self.path) == migrations.head_revision("global")

    def session(self) -> Session:
        return self.session_factory()

    def dispose(self) -> None:
        self.engine.dispose()


@dataclass(frozen=True)
class WorkspaceHandle:
    """Capability to read and write exactly one workspace database."""

    uuid: str
    root: Path
    session_factory: sessionmaker[Session]

    @property
    def files_dir(self) -> Path:
        return self.root / "files"

    def session(self) -> Session:
        return self.session_factory()


class WorkspaceStore:
    def __init__(self, settings: Settings, max_open: int = 16) -> None:
        self.base = settings.workspaces_dir
        self.max_open = max_open
        self._engines: OrderedDict[str, Engine] = OrderedDict()
        self._lock = threading.Lock()

    def root_for(self, ws_uuid: str) -> Path:
        if not UUID_RE.fullmatch(ws_uuid or ""):
            raise WorkspaceNotFoundError(ws_uuid)
        return self.base / ws_uuid

    def db_path(self, ws_uuid: str) -> Path:
        return self.root_for(ws_uuid) / "workspace.db"

    def _engine(self, ws_uuid: str) -> Engine:
        with self._lock:
            engine = self._engines.get(ws_uuid)
            if engine is not None:
                self._engines.move_to_end(ws_uuid)
                return engine
            engine = make_engine(self.db_path(ws_uuid), load_vec=True)
            self._engines[ws_uuid] = engine
            while len(self._engines) > self.max_open:
                _, old = self._engines.popitem(last=False)
                old.dispose()
            return engine

    def create(self, ws_uuid: str) -> WorkspaceHandle:
        root = self.root_for(ws_uuid)
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        (root / "files").mkdir(mode=0o700)
        engine = self._engine(ws_uuid)
        migrations.upgrade(engine, "workspace")
        self.db_path(ws_uuid).chmod(0o600)
        handle = self.open(ws_uuid)
        with handle.session() as s:
            s.add(WorkspaceMeta(key="created_at", value=utcnow().isoformat()))
            s.commit()
        return handle

    def open(self, ws_uuid: str) -> WorkspaceHandle:
        db = self.db_path(ws_uuid)
        if not db.is_file():
            raise WorkspaceNotFoundError(ws_uuid)
        if migrations.current_revision(db) != migrations.head_revision("workspace"):
            raise WorkspaceNeedsMigrationError(ws_uuid)
        engine = self._engine(ws_uuid)
        return WorkspaceHandle(
            uuid=ws_uuid,
            root=self.root_for(ws_uuid),
            session_factory=sessionmaker(engine, expire_on_commit=False),
        )

    def upgrade(self, ws_uuid: str) -> bool:
        """Bring a workspace database to head. Returns True if something was applied."""
        db = self.db_path(ws_uuid)
        if not db.is_file():
            raise WorkspaceNotFoundError(ws_uuid)
        current = migrations.current_revision(db)
        head = migrations.head_revision("workspace")
        if current == head:
            return False
        self.close(ws_uuid)
        migrations.backup(db, current or "base")
        migrations.upgrade(self._engine(ws_uuid), "workspace")
        return True

    def close(self, ws_uuid: str) -> None:
        with self._lock:
            engine = self._engines.pop(ws_uuid, None)
        if engine is not None:
            engine.dispose()

    def destroy(self, ws_uuid: str) -> None:
        """Delete the workspace directory: database, WAL/SHM files and originals."""
        root = self.root_for(ws_uuid)
        self.close(ws_uuid)
        if root.exists():
            shutil.rmtree(root)

    def dispose_all(self) -> None:
        with self._lock:
            engines = list(self._engines.values())
            self._engines.clear()
        for engine in engines:
            engine.dispose()
