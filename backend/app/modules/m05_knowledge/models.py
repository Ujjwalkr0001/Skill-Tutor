"""SQLAlchemy 2.x ORM models for Module 5 knowledge units, change sets, and index manifests."""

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
        - Uses timezone-aware UTC rather than deprecated naive datetime.
    """
    return datetime.now(UTC)


class KnowledgeUnitRecord(Base):
    """Persisted MultimodalKnowledgeUnit row owned by a learner and goal."""

    __tablename__ = "knowledge_units"

    knowledge_unit_id: Mapped[str] = mapped_column(String(64), primary_key=True)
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
    resource_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resources.resource_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    resource_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    knowledge_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    processing_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )


class KnowledgeChangeSetRecord(Base):
    """Durable outbox record of incremental knowledge changes for Modules 6 and 7."""

    __tablename__ = "knowledge_change_sets"

    change_set_id: Mapped[str] = mapped_column(String(64), primary_key=True)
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
    resource_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resources.resource_id", ondelete="CASCADE"),
        nullable=False,
    )
    resource_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
        nullable=False,
    )
    payload: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False, default=dict)
    index_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    processing_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )


class IndexManifestRecord(Base):
    """Metadata tracking published FAISS vector index generations per learner goal."""

    __tablename__ = "index_manifests"

    index_id: Mapped[str] = mapped_column(String(64), primary_key=True)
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
    index_type: Mapped[str] = mapped_column(String(32), nullable=False, default="text_flat_ip")
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    vector_count: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    checksum: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PUBLISHED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
