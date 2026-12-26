"""Create Module 3 resource management, artifact, metadata, and job tables.

Revision ID: 0002_m03_resources
Revises: 0001_m02_learner_profile
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_m03_resources"
down_revision: str | None = "0001_m02_learner_profile"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Create `resources`, `resource_versions`, `media_metadata`,
           `resource_artifacts`, and `resource_jobs` tables with indexes and
           unique constraints.

    Output:
        None: Applies Module 3 database schema changes.

    Edge Cases Considered:
        - Uses portable SQLAlchemy column types for PostgreSQL and SQLite compatibility.
    """
    op.create_table(
        "resources",
        sa.Column("resource_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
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
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("resource_type", sa.String(length=20), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("original_url", sa.Text(), nullable=True),
        sa.Column("normalized_url", sa.Text(), nullable=True),
        sa.Column("external_video_id", sa.String(length=64), nullable=True),
        sa.Column("current_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_resources_learner_id", "resources", ["learner_id"])
    op.create_index("ix_resources_goal_id", "resources", ["goal_id"])
    op.create_index("ix_resources_external_video_id", "resources", ["external_video_id"])

    op.create_table(
        "resource_versions",
        sa.Column("version_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "resource_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resources.resource_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=128), nullable=True),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("mime_type", sa.String(length=128), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("acquisition_status", sa.String(length=32), nullable=False),
        sa.Column("ingestion_status", sa.String(length=32), nullable=False),
        sa.Column("processing_strategy", sa.String(length=40), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("resource_id", "version_number", name="uq_resource_version_number"),
    )
    op.create_index("ix_resource_versions_resource_id", "resource_versions", ["resource_id"])
    op.create_index("ix_resource_versions_content_hash", "resource_versions", ["content_hash"])

    op.create_table(
        "media_metadata",
        sa.Column(
            "resource_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("external_video_id", sa.String(length=64), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("fps", sa.Float(), nullable=True),
        sa.Column("video_codec", sa.String(length=64), nullable=True),
        sa.Column("audio_codec", sa.String(length=64), nullable=True),
        sa.Column("has_audio", sa.Boolean(), nullable=True),
        sa.Column("has_video", sa.Boolean(), nullable=True),
        sa.Column("container_format", sa.String(length=64), nullable=True),
        sa.Column("estimated_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("actual_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("source_language", sa.String(length=32), nullable=True),
        sa.Column("available_caption_languages", sa.JSON(), nullable=False),
        sa.Column("metadata_source", sa.String(length=64), nullable=False),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "resource_artifacts",
        sa.Column("artifact_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "resource_version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("artifact_type", sa.String(length=32), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("content_hash", sa.String(length=128), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("language", sa.String(length=32), nullable=True),
        sa.Column("acquisition_method", sa.String(length=64), nullable=False),
        sa.Column("source_reference", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_resource_artifacts_version_id", "resource_artifacts", ["resource_version_id"]
    )

    op.create_table(
        "resource_jobs",
        sa.Column("job_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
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
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_resource_jobs_resource_id", "resource_jobs", ["resource_id"])
    op.create_index("ix_resource_jobs_version_id", "resource_jobs", ["resource_version_id"])
    op.create_index("ix_resource_jobs_learner_id", "resource_jobs", ["learner_id"])
    op.create_index("ix_resource_jobs_status", "resource_jobs", ["status"])


def downgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Drop Module 3 tables in reverse dependency order.

    Output:
        None: Reverts Module 3 schema changes cleanly.

    Edge Cases Considered:
        - Drops indexes safely before removing tables.
    """
    op.drop_index("ix_resource_jobs_status", table_name="resource_jobs")
    op.drop_index("ix_resource_jobs_learner_id", table_name="resource_jobs")
    op.drop_index("ix_resource_jobs_version_id", table_name="resource_jobs")
    op.drop_index("ix_resource_jobs_resource_id", table_name="resource_jobs")
    op.drop_table("resource_jobs")

    op.drop_index("ix_resource_artifacts_version_id", table_name="resource_artifacts")
    op.drop_table("resource_artifacts")

    op.drop_table("media_metadata")

    op.drop_index("ix_resource_versions_content_hash", table_name="resource_versions")
    op.drop_index("ix_resource_versions_resource_id", table_name="resource_versions")
    op.drop_table("resource_versions")

    op.drop_index("ix_resources_external_video_id", table_name="resources")
    op.drop_index("ix_resources_goal_id", table_name="resources")
    op.drop_index("ix_resources_learner_id", table_name="resources")
    op.drop_table("resources")
