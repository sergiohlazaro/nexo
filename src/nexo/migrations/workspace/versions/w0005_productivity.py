"""Personal notes, favourites, learning items, procedure steps, resolved questions.

Revision ID: w0005
Revises: w0004
Create Date: 2026-11-28

Targets of notes, favourites and learning items are (kind, id) pairs without foreign
keys: they may point at documents, entities or conversations. Services check that the
target exists in this workspace and clean up when it is deleted.
"""

import sqlalchemy as sa
from alembic import op

revision = "w0005"
down_revision = "w0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "personal_note",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("target_kind", sa.String(16), nullable=False, server_default="none"),
        sa.Column("target_id", sa.Integer, nullable=True),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_personal_note_target", "personal_note", ["target_kind", "target_id"])
    op.create_table(
        "favorite",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("target_id", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("kind", "target_id", name="uq_favorite"),
    )
    op.create_table(
        "learning_item",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("target_kind", sa.String(16), nullable=False, server_default="none"),
        sa.Column("target_id", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("learned_at", sa.DateTime, nullable=True),
    )
    op.create_table(
        "procedure_step",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "procedure_id",
            sa.Integer,
            sa.ForeignKey("entity.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("origin", sa.String(12), nullable=False),
        sa.Column("review_status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("document_id", sa.Integer, nullable=True),
        sa.Column("version_id", sa.Integer, nullable=True),
        sa.Column("chunk_id", sa.Integer, nullable=True),
        sa.Column("quote", sa.Text, nullable=False, server_default=""),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("section_path", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_procedure_step_procedure_id", "procedure_step", ["procedure_id"])
    op.add_column("message", sa.Column("resolved_at", sa.DateTime, nullable=True))


def downgrade() -> None:
    op.drop_column("message", "resolved_at")
    op.drop_index("ix_procedure_step_procedure_id", "procedure_step")
    op.drop_table("procedure_step")
    op.drop_table("learning_item")
    op.drop_table("favorite")
    op.drop_index("ix_personal_note_target", "personal_note")
    op.drop_table("personal_note")
