"""Knowledge base: entities, assertions, evidence and conflicts (ADR 0009).

Revision ID: w0004
Revises: w0003
Create Date: 2026-11-27

`evidence` keeps document/version/chunk ids without foreign keys and a snapshot of the
quote and location: the history of where a fact came from must survive the deletion or
reprocessing of its source (the fact then becomes "obsolete" for review).
"""

import sqlalchemy as sa
from alembic import op

revision = "w0004"
down_revision = "w0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "entity",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("origin", sa.String(12), nullable=False, server_default="extracted"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("type", "normalized_name", name="uq_entity_type_name"),
    )
    op.create_table(
        "assertion",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "subject_id",
            sa.Integer,
            sa.ForeignKey("entity.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("predicate", sa.String(30), nullable=False),
        sa.Column("object_entity_id", sa.Integer, sa.ForeignKey("entity.id", ondelete="CASCADE")),
        sa.Column("object_value", sa.String(300), nullable=False, server_default=""),
        sa.Column("object_key", sa.String(320), nullable=False),
        sa.Column("origin", sa.String(12), nullable=False),
        sa.Column("review_status", sa.String(12), nullable=False, server_default="pending"),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        sa.Column("reviewed_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("subject_id", "predicate", "object_key", name="uq_assertion_fact"),
    )
    op.create_index("ix_assertion_object_entity_id", "assertion", ["object_entity_id"])
    op.create_index("ix_assertion_review_status", "assertion", ["review_status"])
    op.create_table(
        "evidence",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "assertion_id",
            sa.Integer,
            sa.ForeignKey("assertion.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("document_id", sa.Integer, nullable=False),
        sa.Column("version_id", sa.Integer, nullable=False),
        sa.Column("chunk_id", sa.Integer, nullable=False),
        sa.Column("quote", sa.Text, nullable=False),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("section_path", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("assertion_id", "version_id", "quote", name="uq_evidence"),
    )
    op.create_index("ix_evidence_assertion_id", "evidence", ["assertion_id"])
    op.create_index("ix_evidence_version_id", "evidence", ["version_id"])
    op.create_table(
        "conflict",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column(
            "assertion_a_id",
            sa.Integer,
            sa.ForeignKey("assertion.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "assertion_b_id",
            sa.Integer,
            sa.ForeignKey("assertion.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(12), nullable=False, server_default="open"),
        sa.Column("resolution", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("resolved_at", sa.DateTime, nullable=True),
        sa.UniqueConstraint("assertion_a_id", "assertion_b_id", name="uq_conflict_pair"),
    )


def downgrade() -> None:
    op.drop_table("conflict")
    op.drop_index("ix_evidence_version_id", "evidence")
    op.drop_index("ix_evidence_assertion_id", "evidence")
    op.drop_table("evidence")
    op.drop_index("ix_assertion_review_status", "assertion")
    op.drop_index("ix_assertion_object_entity_id", "assertion")
    op.drop_table("assertion")
    op.drop_table("entity")
