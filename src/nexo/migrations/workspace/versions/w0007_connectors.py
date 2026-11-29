"""Local connectors: synchronised folders and the files they brought in (Phase 7).

Revision ID: w0007
Revises: w0006
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "w0007"
down_revision = "w0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "connector_source",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("location", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("last_sync_at", sa.DateTime),
        sa.Column("last_status", sa.String(20), nullable=False, server_default="never"),
        sa.Column("last_report_json", sa.Text, nullable=False, server_default="{}"),
    )
    op.create_table(
        "connector_item",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "source_id",
            sa.Integer,
            sa.ForeignKey("connector_source.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rel_path", sa.Text, nullable=False),
        sa.Column("document_id", sa.Integer),  # no FK: the document may be deleted
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("seen_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("source_id", "rel_path", name="uq_connector_item_path"),
    )


def downgrade() -> None:
    op.drop_table("connector_item")
    op.drop_table("connector_source")
