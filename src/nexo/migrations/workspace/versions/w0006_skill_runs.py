"""Execution log of skills (Phase 6).

Revision ID: w0006
Revises: w0005
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op

revision = "w0006"
down_revision = "w0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "skill_run",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("skill", sa.String(40), nullable=False),
        sa.Column("target", sa.String(200), nullable=False, server_default=""),
        sa.Column("params_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("output_json", sa.Text, nullable=False, server_default="{}"),
        sa.Column("error", sa.Text, nullable=False, server_default=""),
        sa.Column("model", sa.String(120), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime, nullable=False),
        sa.Column("duration_ms", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_index("ix_skill_run_started_at", "skill_run", ["started_at"])


def downgrade() -> None:
    op.drop_index("ix_skill_run_started_at", "skill_run")
    op.drop_table("skill_run")
