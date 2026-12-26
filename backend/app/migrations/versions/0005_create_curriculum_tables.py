"""Create Module 07 curriculum, learning module, lesson, task, change set, and pace tables."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_m07_curriculum"
down_revision = "0004_m05_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Create `curricula`, `learning_modules`, `lessons`, `practical_tasks`,
           `curriculum_change_sets`, and `learner_pace_states` tables with indexes
           and foreign key constraints.

    Output:
        None: Applies Module 07 schema migration.

    Edge Cases Considered:
        - Uses ON DELETE CASCADE matching Modules 2–5 ownership hierarchy.
    """
    op.create_table(
        "curricula",
        sa.Column("curriculum_id", sa.String(length=64), primary_key=True),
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
        sa.Column("skill_name", sa.String(length=128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("source_graph_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("total_estimated_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("processing_version", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_curricula_learner_id", "curricula", ["learner_id"])
    op.create_index("ix_curricula_goal_id", "curricula", ["goal_id"])
    op.create_index("ix_curricula_status", "curricula", ["status"])

    op.create_table(
        "learning_modules",
        sa.Column("module_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "curriculum_id",
            sa.String(length=64),
            sa.ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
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
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("difficulty", sa.String(length=24), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learning_modules_curriculum_id", "learning_modules", ["curriculum_id"])
    op.create_index("ix_learning_modules_learner_id", "learning_modules", ["learner_id"])
    op.create_index("ix_learning_modules_goal_id", "learning_modules", ["goal_id"])

    op.create_table(
        "lessons",
        sa.Column("lesson_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "module_id",
            sa.String(length=64),
            sa.ForeignKey("learning_modules.module_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "curriculum_id",
            sa.String(length=64),
            sa.ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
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
        sa.Column("sequence_order", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("lesson_type", sa.String(length=32), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_lessons_module_id", "lessons", ["module_id"])
    op.create_index("ix_lessons_curriculum_id", "lessons", ["curriculum_id"])
    op.create_index("ix_lessons_learner_id", "lessons", ["learner_id"])
    op.create_index("ix_lessons_goal_id", "lessons", ["goal_id"])

    op.create_table(
        "practical_tasks",
        sa.Column("task_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "lesson_id",
            sa.String(length=64),
            sa.ForeignKey("lessons.lesson_id", ondelete="CASCADE"),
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
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_practical_tasks_lesson_id", "practical_tasks", ["lesson_id"])
    op.create_index("ix_practical_tasks_learner_id", "practical_tasks", ["learner_id"])
    op.create_index("ix_practical_tasks_goal_id", "practical_tasks", ["goal_id"])

    op.create_table(
        "curriculum_change_sets",
        sa.Column("curriculum_change_set_id", sa.String(length=64), primary_key=True),
        sa.Column(
            "curriculum_id",
            sa.String(length=64),
            sa.ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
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
        sa.Column("previous_version", sa.Integer(), nullable=False),
        sa.Column("new_version", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_curriculum_change_sets_curriculum_id",
        "curriculum_change_sets",
        ["curriculum_id"],
    )
    op.create_index(
        "ix_curriculum_change_sets_learner_id",
        "curriculum_change_sets",
        ["learner_id"],
    )
    op.create_index(
        "ix_curriculum_change_sets_goal_id",
        "curriculum_change_sets",
        ["goal_id"],
    )

    op.create_table(
        "learner_pace_states",
        sa.Column("pace_state_id", sa.String(length=64), primary_key=True),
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
        sa.Column("speaking_pace", sa.String(length=24), nullable=False, server_default="NORMAL"),
        sa.Column(
            "assistance_level",
            sa.String(length=32),
            nullable=False,
            server_default="STEP_BY_STEP_GUIDANCE",
        ),
        sa.Column("recommended_lesson_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("insert_remediation", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_learner_pace_states_learner_id", "learner_pace_states", ["learner_id"])
    op.create_index("ix_learner_pace_states_goal_id", "learner_pace_states", ["goal_id"])


def downgrade() -> None:
    """
    Input:
        None.

    Processing:
        1. Drop all Module 07 tables in reverse dependency order.

    Output:
        None: Reverts Module 07 schema migration.

    Edge Cases Considered:
        - Safe reversal respecting foreign keys.
    """
    op.drop_table("learner_pace_states")
    op.drop_table("curriculum_change_sets")
    op.drop_table("practical_tasks")
    op.drop_table("lessons")
    op.drop_table("learning_modules")
    op.drop_table("curricula")
