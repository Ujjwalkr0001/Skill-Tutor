"""SQLAlchemy 2.x ORM models for Module 07 versioned curricula and learning paths."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


def _utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return the current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp.

    Edge Cases Considered:
        - Avoids naive datetime objects.
    """
    return datetime.now(UTC)


class CurriculumRecord(Base):
    """Persisted versioned curriculum aggregate owned by a learner and goal."""

    __tablename__ = "curricula"

    curriculum_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    skill_name: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE", index=True)
    source_graph_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    total_estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    processing_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class LearningModuleRecord(Base):
    """Persisted LearningModule row linked to a CurriculumRecord."""

    __tablename__ = "learning_modules"

    module_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    curriculum_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(24), nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class LessonRecord(Base):
    """Persisted Lesson row linked to a LearningModuleRecord."""

    __tablename__ = "lessons"

    lesson_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    module_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("learning_modules.module_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    curriculum_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    lesson_type: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class PracticalTaskRecord(Base):
    """Persisted PracticalTask row linked to a LessonRecord."""

    __tablename__ = "practical_tasks"

    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    lesson_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("lessons.lesson_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    estimated_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class CurriculumChangeSetRecord(Base):
    """Durable log of incremental curriculum revisions."""

    __tablename__ = "curriculum_change_sets"

    curriculum_change_set_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    curriculum_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("curricula.curriculum_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    previous_version: Mapped[int] = mapped_column(Integer, nullable=False)
    new_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class LearnerPaceStateRecord(Base):
    """Persisted adaptive pacing state per learner and goal."""

    __tablename__ = "learner_pace_states"

    pace_state_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_goals.goal_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    speaking_pace: Mapped[str] = mapped_column(String(24), nullable=False, default="NORMAL")
    assistance_level: Mapped[str] = mapped_column(
        String(32), nullable=False, default="STEP_BY_STEP_GUIDANCE"
    )
    recommended_lesson_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    insert_remediation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )
