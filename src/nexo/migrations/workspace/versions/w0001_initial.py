"""Initial workspace schema: documents, versions, chunks, FTS5 index and jobs.

Revision ID: w0001
Revises:
Create Date: 2026-11-27
"""

import sqlalchemy as sa
from alembic import op

revision = "w0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace_meta",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
    )
    op.create_table(
        "document",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("deleted_at", sa.DateTime, nullable=True),
    )
    op.create_table(
        "document_version",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "document_id",
            sa.Integer,
            sa.ForeignKey("document.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("mime_type", sa.String(80), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("status_detail", sa.Text, nullable=False, server_default=""),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("processed_at", sa.DateTime, nullable=True),
    )
    op.create_index("ix_document_version_sha256", "document_version", ["sha256"])
    op.create_table(
        "chunk",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "version_id",
            sa.Integer,
            sa.ForeignKey("document_version.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("section_path", sa.Text, nullable=False, server_default=""),
        sa.Column("char_start", sa.Integer, nullable=True),
        sa.Column("char_end", sa.Integer, nullable=True),
    )
    op.create_index("ix_chunk_version_id", "chunk", ["version_id"])
    op.create_table(
        "job",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("target_id", sa.Integer, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer, nullable=False, server_default="3"),
        sa.Column("run_after", sa.DateTime, nullable=False),
        sa.Column("lease_until", sa.DateTime, nullable=True),
        sa.Column("last_error", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_job_status_run_after", "job", ["status", "run_after"])

    # Lexical index (ADR 0003): external-content FTS5 kept in sync by triggers, so a
    # chunk and its index entry are always written or deleted in the same transaction.
    op.execute(
        """
        CREATE VIRTUAL TABLE chunk_fts USING fts5(
            text, section_path,
            content='chunk', content_rowid='id',
            tokenize='unicode61 remove_diacritics 2'
        )
        """
    )
    op.execute(
        """
        CREATE TRIGGER chunk_ai AFTER INSERT ON chunk BEGIN
            INSERT INTO chunk_fts(rowid, text, section_path)
            VALUES (new.id, new.text, new.section_path);
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER chunk_ad AFTER DELETE ON chunk BEGIN
            INSERT INTO chunk_fts(chunk_fts, rowid, text, section_path)
            VALUES ('delete', old.id, old.text, old.section_path);
        END
        """
    )
    op.execute(
        """
        CREATE TRIGGER chunk_au AFTER UPDATE ON chunk BEGIN
            INSERT INTO chunk_fts(chunk_fts, rowid, text, section_path)
            VALUES ('delete', old.id, old.text, old.section_path);
            INSERT INTO chunk_fts(rowid, text, section_path)
            VALUES (new.id, new.text, new.section_path);
        END
        """
    )


def downgrade() -> None:
    for trigger in ("chunk_au", "chunk_ad", "chunk_ai"):
        op.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    op.execute("DROP TABLE IF EXISTS chunk_fts")
    op.drop_index("ix_job_status_run_after", "job")
    op.drop_table("job")
    op.drop_index("ix_chunk_version_id", "chunk")
    op.drop_table("chunk")
    op.drop_index("ix_document_version_sha256", "document_version")
    for table in ("document_version", "document", "workspace_meta"):
        op.drop_table(table)
