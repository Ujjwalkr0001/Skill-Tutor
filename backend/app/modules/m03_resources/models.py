"""SQLAlchemy 2.x ORM models for Module 3 resources, versions, artifacts, and jobs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.database import Base
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    ArtifactType,
    IngestionStatus,
    JobStatus,
    JobType,
    ProcessingStrategy,
    ResourceType,
)


def _utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return the current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp with `tzinfo=datetime.UTC`.

    Edge Cases Considered:
        - Uses timezone-aware UTC instead of deprecated `datetime.utcnow()`.
    """
    return datetime.now(UTC)


class Resource(Base):
    """Logical learning resource owned by a learner and linked to a learning goal."""

    __tablename__ = "resources"

    resource_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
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
    resource_type: Mapped[ResourceType] = mapped_column(
        Enum(ResourceType, native_enum=False, length=20),
        nullable=False,
    )
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    original_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalized_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_video_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    versions: Mapped[list[ResourceVersion]] = relationship(
        back_populates="resource",
        cascade="all, delete-orphan",
    )


class ResourceVersion(Base):
    """Versioned snapshot of a resource with separate acquisition and ingestion states."""

    __tablename__ = "resource_versions"
    __table_args__ = (
        UniqueConstraint("resource_id", "version_number", name="uq_resource_version_number"),
    )

    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    resource_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resources.resource_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    acquisition_status: Mapped[AcquisitionStatus] = mapped_column(
        Enum(AcquisitionStatus, native_enum=False, length=32),
        nullable=False,
        default=AcquisitionStatus.NOT_REQUIRED,
    )
    ingestion_status: Mapped[IngestionStatus] = mapped_column(
        Enum(IngestionStatus, native_enum=False, length=32),
        nullable=False,
        default=IngestionStatus.PENDING,
    )
    processing_strategy: Mapped[ProcessingStrategy] = mapped_column(
        Enum(ProcessingStrategy, native_enum=False, length=40),
        nullable=False,
        default=ProcessingStrategy.UNAVAILABLE,
    )
    limitations: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    resource: Mapped[Resource] = relationship(back_populates="versions")
    media_metadata: Mapped[MediaMetadata | None] = relationship(
        back_populates="resource_version",
        uselist=False,
        cascade="all, delete-orphan",
    )
    artifacts: Mapped[list[ResourceArtifact]] = relationship(
        back_populates="resource_version",
        cascade="all, delete-orphan",
    )


class MediaMetadata(Base):
    """Technical metadata for local or remote audio/video media."""

    __tablename__ = "media_metadata"

    resource_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
        primary_key=True,
    )
    external_video_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fps: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String(64), nullable=True)
    has_audio: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    has_video: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    container_format: Mapped[str | None] = mapped_column(String(64), nullable=True)
    estimated_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    actual_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    available_caption_languages: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    metadata_source: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    inspected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    resource_version: Mapped[ResourceVersion] = relationship(back_populates="media_metadata")


class ResourceArtifact(Base):
    """Individual stored artifact (file, video, transcript, subtitle, metadata JSON)."""

    __tablename__ = "resource_artifacts"

    artifact_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    resource_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resource_versions.version_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    artifact_type: Mapped[ArtifactType] = mapped_column(
        Enum(ArtifactType, native_enum=False, length=32),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    acquisition_method: Mapped[str] = mapped_column(String(64), nullable=False)
    source_reference: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )

    resource_version: Mapped[ResourceVersion] = relationship(back_populates="artifacts")


class ResourceJob(Base):
    """Persistent PostgreSQL-backed background job for acquisition and future ingestion."""

    __tablename__ = "resource_jobs"

    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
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
    learner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learners.learner_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    job_type: Mapped[JobType] = mapped_column(
        Enum(JobType, native_enum=False, length=32),
        nullable=False,
    )
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False, length=24),
        nullable=False,
        default=JobStatus.PENDING,
        index=True,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now, nullable=False
    )
