"""Create Module 2 learner profile tables.

Revision ID: 0001_m02_learner_profile
Revises: None
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_m02_learner_profile"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Create `learners` table with unique index on `email`.
        2. Create `learner_preferences` table linked to `learners` with CASCADE delete.
        3. Create `learning_goals` table linked to `learners` with CASCADE delete.
        4. Create `consent_preferences` table linked to `learners` with CASCADE delete.

    Output:
        None: Creates all Module 2 database tables.

    Edge Cases Considered:
        - Uses portable SQLAlchemy types (`Uuid`, `JSON`, `DateTime(timezone=True)`,
          non-native string enums) for consistent behavior across PostgreSQL and SQLite.
    """
    op.create_table(
        "learners",
        sa.Column("learner_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learners_email", "learners", ["email"], unique=True)

    op.create_table(
        "learner_preferences",
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("preferred_language", sa.String(length=20), nullable=False),
        sa.Column("secondary_languages", sa.JSON(), nullable=False),
        sa.Column("speaking_pace", sa.String(length=20), nullable=False),
        sa.Column("explanation_detail", sa.String(length=20), nullable=False),
        sa.Column("preferred_learning_modality", sa.String(length=20), nullable=False),
        sa.Column("daily_available_minutes", sa.Integer(), nullable=False),
        sa.Column("learning_days_per_week", sa.Integer(), nullable=False),
        sa.Column("accessibility_preferences", sa.JSON(), nullable=False),
        sa.Column("connectivity_preference", sa.String(length=20), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "learning_goals",
        sa.Column("goal_id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("skill_name", sa.String(length=120), nullable=False),
        sa.Column("goal_description", sa.Text(), nullable=False),
        sa.Column("self_reported_skill_level", sa.String(length=20), nullable=False),
        sa.Column("desired_skill_level", sa.String(length=20), nullable=False),
        sa.Column("prior_experience_notes", sa.Text(), nullable=False),
        sa.Column("learning_objective", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learning_goals_learner_id", "learning_goals", ["learner_id"])

    op.create_table(
        "consent_preferences",
        sa.Column(
            "learner_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("learners.learner_id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("microphone_preference", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("camera_preference", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "screen_sharing_preference", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("recording_preference", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Drop Module 2 child tables before parent `learners` table to satisfy foreign keys.

    Output:
        None: Reverts Module 2 schema changes cleanly.

    Edge Cases Considered:
        - Drops indexes cleanly along with their owning tables.
    """
    op.drop_table("consent_preferences")
    op.drop_index("ix_learning_goals_learner_id", table_name="learning_goals")
    op.drop_table("learning_goals")
    op.drop_table("learner_preferences")
    op.drop_index("ix_learners_email", table_name="learners")
    op.drop_table("learners")
