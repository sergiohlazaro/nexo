"""ORM models of a workspace database (`workspaces/<uuid>/workspace.db`).

The FTS5 table `chunk_fts` and its triggers are created by the migration with raw
SQL; they are not mapped here.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Column, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, foreign, mapped_column, relationship

from nexo.storage.db import utcnow

# Document version statuses, shown in Spanish by the UI.
STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_COMPLETED = "completed"
STATUS_WARNINGS = "completed_with_warnings"
STATUS_ERROR = "error"
DONE_STATUSES = (STATUS_COMPLETED, STATUS_WARNINGS)

# Confidentiality levels accepted for documents (stored value -> label).
CONFIDENTIALITY = {
    "publica": "Pública",
    "interna": "Interna",
    "confidencial": "Confidencial",
    "restringida": "Restringida",
}


class WorkspaceBase(DeclarativeBase):
    pass


class WorkspaceMeta(WorkspaceBase):
    __tablename__ = "workspace_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class Category(WorkspaceBase):
    __tablename__ = "category"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class Tag(WorkspaceBase):
    __tablename__ = "tag"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)


document_tag = Table(
    "document_tag",
    WorkspaceBase.metadata,
    Column("document_id", ForeignKey("document.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True),
)


class Document(WorkspaceBase):
    __tablename__ = "document"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    deleted_at: Mapped[datetime | None]
    # No FOREIGN KEY in the schema (see migration w0002); integrity kept by services.
    category_id: Mapped[int | None] = mapped_column(Integer, index=True)
    owner_department: Mapped[str] = mapped_column(String(120), default="")
    confidentiality: Mapped[str] = mapped_column(String(20), default="")
    document_date: Mapped[date | None]
    valid_until: Mapped[date | None]

    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="document", order_by="DocumentVersion.id"
    )
    category: Mapped[Category | None] = relationship(
        primaryjoin=lambda: foreign(Document.category_id) == Category.id,
        viewonly=True,
        lazy="joined",
    )
    tags: Mapped[list[Tag]] = relationship(
        secondary=document_tag, order_by=lambda: Tag.name, lazy="selectin"
    )

    @property
    def current_version(self) -> DocumentVersion | None:
        """Latest uploaded version (its status is the one shown in lists)."""
        return self.versions[-1] if self.versions else None

    @property
    def effective_version(self) -> DocumentVersion | None:
        """Version treated as current: the newest processed one not superseded.

        While a new version is still being processed (or if it failed), the previous
        one remains the effective version."""
        for version in reversed(self.versions):
            if version.superseded_at is None and version.status in DONE_STATUSES:
                return version
        return self.current_version

    @property
    def is_expired(self) -> bool:
        return self.valid_until is not None and self.valid_until < date.today()

    @property
    def confidentiality_label(self) -> str:
        return CONFIDENTIALITY.get(self.confidentiality, "")


class DocumentVersion(WorkspaceBase):
    __tablename__ = "document_version"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"))
    original_filename: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(16))  # pdf | markdown | text | docx
    mime_type: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default=STATUS_PENDING)
    status_detail: Mapped[str] = mapped_column(Text, default="")
    page_count: Mapped[int | None]
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    processed_at: Mapped[datetime | None]
    version_label: Mapped[str] = mapped_column(String(40), default="")
    supersedes_id: Mapped[int | None] = mapped_column(Integer)
    superseded_at: Mapped[datetime | None]

    document: Mapped[Document] = relationship(back_populates="versions")


class Chunk(WorkspaceBase):
    __tablename__ = "chunk"

    id: Mapped[int] = mapped_column(primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("document_version.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None]
    section_path: Mapped[str] = mapped_column(Text, default="")
    char_start: Mapped[int | None]
    char_end: Mapped[int | None]


class Job(WorkspaceBase):
    __tablename__ = "job"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(default=utcnow)
    lease_until: Mapped[datetime | None]
    last_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Conversation(WorkspaceBase):
    __tablename__ = "conversation"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    messages: Mapped[list[Message]] = relationship(
        back_populates="conversation", order_by="Message.id", cascade="all, delete-orphan"
    )


class Message(WorkspaceBase):
    __tablename__ = "message"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversation.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="")
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    model: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
    citations: Mapped[list[Citation]] = relationship(
        order_by="Citation.id", cascade="all, delete-orphan", lazy="selectin"
    )


class Citation(WorkspaceBase):
    __tablename__ = "citation"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("message.id", ondelete="CASCADE"), index=True
    )
    alias: Mapped[str] = mapped_column(String(8))
    # No foreign keys: the history outlives deleted documents (and says so).
    chunk_id: Mapped[int] = mapped_column(Integer, index=True)
    document_id: Mapped[int] = mapped_column(Integer)
    version_id: Mapped[int] = mapped_column(Integer)


class Entity(WorkspaceBase):
    __tablename__ = "entity"

    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(12), default="extracted")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Assertion(WorkspaceBase):
    __tablename__ = "assertion"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey("entity.id", ondelete="CASCADE"))
    predicate: Mapped[str] = mapped_column(String(30))
    object_entity_id: Mapped[int | None] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    object_value: Mapped[str] = mapped_column(String(300), default="")
    object_key: Mapped[str] = mapped_column(String(320))
    origin: Mapped[str] = mapped_column(String(12))
    review_status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    note: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    subject: Mapped[Entity] = relationship(foreign_keys=[subject_id], lazy="joined")
    object_entity: Mapped[Entity | None] = relationship(
        foreign_keys=[object_entity_id], lazy="joined"
    )
    evidence: Mapped[list[Evidence]] = relationship(
        order_by="Evidence.id", cascade="all, delete-orphan", lazy="selectin"
    )


class Evidence(WorkspaceBase):
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    assertion_id: Mapped[int] = mapped_column(
        ForeignKey("assertion.id", ondelete="CASCADE"), index=True
    )
    # No foreign keys: provenance outlives deleted or reprocessed sources.
    document_id: Mapped[int] = mapped_column(Integer)
    version_id: Mapped[int] = mapped_column(Integer, index=True)
    chunk_id: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None]
    section_path: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Conflict(WorkspaceBase):
    __tablename__ = "conflict"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    assertion_a_id: Mapped[int] = mapped_column(ForeignKey("assertion.id", ondelete="CASCADE"))
    assertion_b_id: Mapped[int] = mapped_column(ForeignKey("assertion.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(12), default="open")
    resolution: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]

    assertion_a: Mapped[Assertion] = relationship(foreign_keys=[assertion_a_id], lazy="joined")
    assertion_b: Mapped[Assertion] = relationship(foreign_keys=[assertion_b_id], lazy="joined")


class PersonalNote(WorkspaceBase):
    """Personal knowledge of the user: never corporate, never an assistant source."""

    __tablename__ = "personal_note"

    id: Mapped[int] = mapped_column(primary_key=True)
    target_kind: Mapped[str] = mapped_column(String(16), default="none")
    target_id: Mapped[int | None]
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Favorite(WorkspaceBase):
    __tablename__ = "favorite"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    target_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class LearningItem(WorkspaceBase):
    __tablename__ = "learning_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="pending")
    target_kind: Mapped[str] = mapped_column(String(16), default="none")
    target_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    learned_at: Mapped[datetime | None]


class ProcedureStep(WorkspaceBase):
    __tablename__ = "procedure_step"

    id: Mapped[int] = mapped_column(primary_key=True)
    procedure_id: Mapped[int] = mapped_column(
        ForeignKey("entity.id", ondelete="CASCADE"), index=True
    )
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    origin: Mapped[str] = mapped_column(String(12))  # extracted | own
    review_status: Mapped[str] = mapped_column(String(12), default="pending")
    document_id: Mapped[int | None]
    version_id: Mapped[int | None]
    chunk_id: Mapped[int | None]
    quote: Mapped[str] = mapped_column(Text, default="")
    page: Mapped[int | None]
    section_path: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class SkillRun(WorkspaceBase):
    __tablename__ = "skill_run"

    id: Mapped[int] = mapped_column(primary_key=True)
    skill: Mapped[str] = mapped_column(String(40))
    target: Mapped[str] = mapped_column(String(200), default="")
    params_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(20))  # ok | error | ai_unavailable
    output_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(120), default="")
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class ConnectorSource(WorkspaceBase):
    """A local source synchronised into the workspace (Phase 7: folders only)."""

    __tablename__ = "connector_source"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    location: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_sync_at: Mapped[datetime | None]
    last_status: Mapped[str] = mapped_column(String(20), default="never")
    last_report_json: Mapped[str] = mapped_column(Text, default="{}")

    items: Mapped[list[ConnectorItem]] = relationship(
        back_populates="source", cascade="all, delete-orphan", passive_deletes=True
    )


class ConnectorItem(WorkspaceBase):
    __tablename__ = "connector_item"
    __table_args__ = (UniqueConstraint("source_id", "rel_path", name="uq_connector_item_path"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("connector_source.id", ondelete="CASCADE"))
    rel_path: Mapped[str] = mapped_column(Text)
    document_id: Mapped[int | None]
    sha256: Mapped[str] = mapped_column(String(64))
    seen_at: Mapped[datetime] = mapped_column(default=utcnow)

    source: Mapped[ConnectorSource] = relationship(back_populates="items")
