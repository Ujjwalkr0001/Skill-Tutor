"""Create Module 5 knowledge units, change sets, and index manifests tables.

Revision ID: 0004_m05_knowledge
Revises: 0003_m04_ingestion
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_m05_knowledge"
down_revision: str | None = "0003_m04_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Create `knowledge_units`, `knowledge_change_sets`, and `index_manifests`
           tables with foreign keys and indexes.

    Output:
        None: Creates Module 5 persistence tables.

    Edge Cases Considered:
        - Uses portable SQLAlchemy column types for PostgreSQL and SQLite compatibility.
    """
    op.create_table(
        "knowledge_units",
        sa.Column("knowledge_unit_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "goal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resources.resource_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("knowledge_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("content_hash", sa.String(length=128), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processing_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_knowledge_units_learner_id", "knowledge_units", ["learner_id"])
    op.create_index("ix_knowledge_units_goal_id", "knowledge_units", ["goal_id"])
    op.create_index("ix_knowledge_units_resource_id", "knowledge_units", ["resource_id"])
    op.create_index("ix_knowledge_units_version_id", "knowledge_units", ["resource_version_id"])
    op.create_index("ix_knowledge_units_type", "knowledge_units", ["knowledge_type"])
    op.create_index("ix_knowledge_units_content_hash", "knowledge_units", ["content_hash"])
    op.create_index("ix_knowledge_units_is_active", "knowledge_units", ["is_active"])

    op.create_table(
        "knowledge_change_sets",
        sa.Column("change_set_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "goal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resources.resource_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("index_version", sa.Integer(), nullable=False),
        sa.Column("processing_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_knowledge_change_sets_learner_id", "knowledge_change_sets", ["learner_id"])
    op.create_index("ix_knowledge_change_sets_goal_id", "knowledge_change_sets", ["goal_id"])

    op.create_table(
        "index_manifests",
        sa.Column("index_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "goal_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("index_type", sa.String(length=32), nullable=False),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_dimension", sa.Integer(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("vector_count", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("checksum", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_index_manifests_learner_id", "index_manifests", ["learner_id"])
    op.create_index("ix_index_manifests_goal_id", "index_manifests", ["goal_id"])


def downgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Drop Module 5 tables and indexes safely in reverse order.

    Output:
        None: Reverts Module 5 schema changes cleanly.

    Edge Cases Considered:
        - Drops indexes before dropping their owning tables.
    """
    op.drop_index("ix_index_manifests_goal_id", table_name="index_manifests")
    op.drop_index("ix_index_manifests_learner_id", table_name="index_manifests")
    op.drop_table("index_manifests")

    op.drop_index("ix_knowledge_change_sets_goal_id", table_name="knowledge_change_sets")
    op.drop_index("ix_knowledge_change_sets_learner_id", table_name="knowledge_change_sets")
    op.drop_table("knowledge_change_sets")

    op.drop_index("ix_knowledge_units_is_active", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_content_hash", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_type", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_version_id", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_resource_id", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_goal_id", table_name="knowledge_units")
    op.drop_index("ix_knowledge_units_learner_id", table_name="knowledge_units")
    op.drop_table("knowledge_units")
