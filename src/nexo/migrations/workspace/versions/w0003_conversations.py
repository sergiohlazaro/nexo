"""Assistant conversations, messages and citations.

Revision ID: w0003
Revises: w0002
Create Date: 2026-11-27

`citation.chunk_id` has no foreign key on purpose: the history must survive the
deletion of a cited document and be able to say that the source no longer exists.
"""

import sqlalchemy as sa
from alembic import op

revision = "w0003"
down_revision = "w0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "message",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "conversation_id",
            sa.Integer,
            sa.ForeignKey("conversation.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default=""),
        sa.Column("payload_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("model", sa.String(120), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_message_conversation_id", "message", ["conversation_id"])
    op.create_table(
        "citation",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "message_id",
            sa.Integer,
            sa.ForeignKey("message.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias", sa.String(8), nullable=False),
        sa.Column("chunk_id", sa.Integer, nullable=False),
        sa.Column("document_id", sa.Integer, nullable=False),
        sa.Column("version_id", sa.Integer, nullable=False),
    )
    op.create_index("ix_citation_message_id", "citation", ["message_id"])
    op.create_index("ix_citation_chunk_id", "citation", ["chunk_id"])


def downgrade() -> None:
    op.drop_index("ix_citation_chunk_id", "citation")
    op.drop_index("ix_citation_message_id", "citation")
    op.drop_table("citation")
    op.drop_index("ix_message_conversation_id", "message")
    op.drop_table("message")
    op.drop_table("conversation")
