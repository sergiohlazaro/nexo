"""Document metadata, categories, tags and versioning.

Revision ID: w0002
Revises: w0001
Create Date: 2026-11-27

New columns are added with plain ALTER TABLE ADD COLUMN, never with batch mode: batch
mode rebuilds the table, and with foreign keys enabled dropping the old table would
cascade-delete every chunk. For the same reason the new reference columns
(category_id, supersedes_id) carry no FOREIGN KEY constraint; integrity is kept by the
services (and SQLite cannot drop a column that is part of a foreign key).
"""

import sqlalchemy as sa
from alembic import op

revision = "w0002"
down_revision = "w0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "category",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(80), nullable=False, unique=True),
    )
    op.create_table(
        "tag",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(60), nullable=False, unique=True),
    )
    op.create_table(
        "document_tag",
        sa.Column(
            "document_id",
            sa.Integer,
            sa.ForeignKey("document.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tag_id", sa.Integer, sa.ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.add_column("document", sa.Column("category_id", sa.Integer, nullable=True))
    op.add_column(
        "document",
        sa.Column("owner_department", sa.String(120), nullable=False, server_default=""),
    )
    op.add_column(
        "document", sa.Column("confidentiality", sa.String(20), nullable=False, server_default="")
    )
    op.add_column("document", sa.Column("document_date", sa.Date, nullable=True))
    op.add_column("document", sa.Column("valid_until", sa.Date, nullable=True))
    op.create_index("ix_document_category_id", "document", ["category_id"])

    op.add_column(
        "document_version",
        sa.Column("version_label", sa.String(40), nullable=False, server_default=""),
    )
    op.add_column("document_version", sa.Column("supersedes_id", sa.Integer, nullable=True))
    op.add_column("document_version", sa.Column("superseded_at", sa.DateTime, nullable=True))


def downgrade() -> None:
    # Native ALTER TABLE DROP COLUMN (SQLite >= 3.35); indexes must go first.
    for column in ("superseded_at", "supersedes_id", "version_label"):
        op.drop_column("document_version", column)
    op.drop_index("ix_document_category_id", "document")
    for column in (
        "valid_until",
        "document_date",
        "confidentiality",
        "owner_department",
        "category_id",
    ):
        op.drop_column("document", column)
    op.drop_table("document_tag")
    op.drop_table("tag")
    op.drop_table("category")
