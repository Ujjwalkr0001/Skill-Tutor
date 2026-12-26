"""SQLAlchemy 2.x ORM models for Module 2 learner profile entities."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    GoalStatus,
    LearningModality,
    SkillLevel,
    SpeakingPace,
)


def utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return the current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp with `tzinfo=datetime.UTC`.

    Edge Cases Considered:
        - Uses timezone-aware UTC rather than deprecated `datetime.utcnow()`.
    """
    return datetime.now(UTC)


class Learner(Base):
    """Persistent learner identity separated from individual learning goals."""

    __tablename__ = "learners"

    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    preferences: Mapped[LearnerPreferences] = relationship(
        back_populates="learner",
        uselist=False,
        cascade="all, delete-orphan",
    )
    consent: Mapped[ConsentPreferences] = relationship(
        back_populates="learner",
        uselist=False,
        cascade="all, delete-orphan",
    )
    goals: Mapped[list[LearningGoal]] = relationship(
        back_populates="learner",
        cascade="all, delete-orphan",
    )


class LearnerPreferences(Base):
    """General language, pacing, availability, and accessibility preferences."""

    __tablename__ = "learner_preferences"

    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        primary_key=True,
    )
    preferred_language: Mapped[str] = mapped_column(String(20), nullable=False, default="hi-IN")
    secondary_languages: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    speaking_pace: Mapped[SpeakingPace] = mapped_column(
        Enum(SpeakingPace, native_enum=False, length=20),
        nullable=False,
        default=SpeakingPace.NORMAL,
    )
    explanation_detail: Mapped[ExplanationDetail] = mapped_column(
        Enum(ExplanationDetail, native_enum=False, length=20),
        nullable=False,
        default=ExplanationDetail.SIMPLE,
    )
    preferred_learning_modality: Mapped[LearningModality] = mapped_column(
        Enum(LearningModality, native_enum=False, length=20),
        nullable=False,
        default=LearningModality.MIXED,
    )
    daily_available_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    learning_days_per_week: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    accessibility_preferences: Mapped[dict[str, bool | str]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    connectivity_preference: Mapped[ConnectivityPreference] = mapped_column(
        Enum(ConnectivityPreference, native_enum=False, length=20),
        nullable=False,
        default=ConnectivityPreference.STANDARD,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    learner: Mapped[Learner] = relationship(back_populates="preferences")


class LearningGoal(Base):
    """Individual skill goal maintained by a learner (many goals per learner)."""

    __tablename__ = "learning_goals"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    skill_name: Mapped[str] = mapped_column(String(120), nullable=False)
    goal_description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    self_reported_skill_level: Mapped[SkillLevel] = mapped_column(
        Enum(SkillLevel, native_enum=False, length=20),
        nullable=False,
        default=SkillLevel.UNKNOWN,
    )
    desired_skill_level: Mapped[SkillLevel] = mapped_column(
        Enum(SkillLevel, native_enum=False, length=20),
        nullable=False,
        default=SkillLevel.INTERMEDIATE,
    )
    prior_experience_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    learning_objective: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[GoalStatus] = mapped_column(
        Enum(GoalStatus, native_enum=False, length=20),
        nullable=False,
        default=GoalStatus.ACTIVE,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    learner: Mapped[Learner] = relationship(back_populates="goals")


class ConsentPreferences(Base):
    """Privacy and media consent preferences (recording disabled by default)."""

    __tablename__ = "consent_preferences"

    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        primary_key=True,
    )
    microphone_preference: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    camera_preference: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    screen_sharing_preference: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recording_preference: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    learner: Mapped[Learner] = relationship(back_populates="consent")
