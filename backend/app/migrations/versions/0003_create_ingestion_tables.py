"""Create Module 4 source artifacts and ingestion run summary tables.

Revision ID: 0003_m04_ingestion
Revises: 0002_m03_resources
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_m04_ingestion"
down_revision: str | None = "0002_m03_resources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Create `source_artifacts` and `ingestion_runs` tables with foreign keys
           and indexes referencing Module 2 and Module 3 tables.

    Output:
        None: Creates Module 4 persistence tables.

    Edge Cases Considered:
        - Uses portable SQLAlchemy types for PostgreSQL and SQLite compatibility.
    """
    op.create_table(
        "source_artifacts",
        sa.Column("artifact_id", sa.String(length=64), primary_key=True, nullable=False),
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
        sa.Column("artifact_type", sa.String(length=64), nullable=False),
        sa.Column("modality", sa.String(length=32), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=True),
        sa.Column("visual_description", sa.Text(), nullable=True),
        sa.Column("source_locator", sa.String(length=255), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("start_timestamp_ms", sa.Integer(), nullable=True),
        sa.Column("end_timestamp_ms", sa.Integer(), nullable=True),
        sa.Column("extraction_method", sa.String(length=64), nullable=False),
        sa.Column("provider_name", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("evidence_quality", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processing_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_source_artifacts_resource_id", "source_artifacts", ["resource_id"])
    op.create_index("ix_source_artifacts_version_id", "source_artifacts", ["resource_version_id"])
    op.create_index("ix_source_artifacts_learner_id", "source_artifacts", ["learner_id"])
    op.create_index("ix_source_artifacts_goal_id", "source_artifacts", ["goal_id"])

    op.create_table(
        "ingestion_runs",
        sa.Column("run_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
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
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("summary_payload", sa.JSON(), nullable=False),
        sa.Column("processing_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ingestion_runs_resource_id", "ingestion_runs", ["resource_id"])
    op.create_index("ix_ingestion_runs_version_id", "ingestion_runs", ["resource_version_id"])


def downgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Drop `ingestion_runs` and `source_artifacts` tables and indexes.

    Output:
        None: Reverts Module 4 database schema changes cleanly.

    Edge Cases Considered:
        - Drops indexes safely before removing tables.
    """
    op.drop_index("ix_ingestion_runs_version_id", table_name="ingestion_runs")
    op.drop_index("ix_ingestion_runs_resource_id", table_name="ingestion_runs")
    op.drop_table("ingestion_runs")

    op.drop_index("ix_source_artifacts_goal_id", table_name="source_artifacts")
    op.drop_index("ix_source_artifacts_learner_id", table_name="source_artifacts")
    op.drop_index("ix_source_artifacts_version_id", table_name="source_artifacts")
    op.drop_index("ix_source_artifacts_resource_id", table_name="source_artifacts")
    op.drop_table("source_artifacts")
