"""Pydantic v2 schemas and Module 4 handoff contracts for Module 3."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    ArtifactType,
    CaptionSourceType,
    IngestionStatus,
    JobStatus,
    JobType,
    ProcessingStrategy,
    ResourceType,
)


class TranscriptSegment(BaseModel):
    """Normalized timestamped caption segment preserving provenance."""

    segment_id: str
    start_seconds: float = Field(..., ge=0.0)
    end_seconds: float | None = Field(default=None, ge=0.0)
    text: str
    language: str | None = None
    source_type: CaptionSourceType = CaptionSourceType.UNKNOWN


class NormalizedTranscript(BaseModel):
    """Normalized transcript document stored as a JSON artifact."""

    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    language: str | None = None
    source_type: CaptionSourceType = CaptionSourceType.UNKNOWN
    segments: list[TranscriptSegment] = Field(default_factory=list)


class Resolution(BaseModel):
    """Video frame resolution in pixels."""

    width: int = Field(..., ge=1)
    height: int = Field(..., ge=1)


class RemoteVideoMetadata(BaseModel):
    """Metadata returned by a YouTube metadata provider before acquisition."""

    video_id: str
    title: str | None = None
    duration_seconds: float | None = None
    source_url: str
    available_caption_languages: list[str] = Field(default_factory=list)
    estimated_size_bytes: int | None = None
    availability_status: str = "available"
    metadata_source: str = "unknown"
    is_authorized_for_download: bool = False


class AcquisitionDecision(BaseModel):
    """Deterministic decision returned by the video acquisition policy."""

    acquire_video: bool
    acquire_transcript: bool
    recommended_processing_strategy: ProcessingStrategy
    decision_reason: str
    applicable_limits: dict[str, int | float | bool] = Field(default_factory=dict)
    known_limitations: list[str] = Field(default_factory=list)


class MediaInspectionResult(BaseModel):
    """Technical metadata extracted from a local audio/video file via FFprobe."""

    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    has_audio: bool | None = None
    has_video: bool | None = None
    container_format: str | None = None
    metadata_source: str = "ffprobe"


class URLRegistrationRequest(BaseModel):
    """Request payload for registering a YouTube or website URL resource."""

    url: str = Field(..., min_length=8, max_length=2048)
    title: str | None = Field(default=None, max_length=255)


class ResourceResponse(BaseModel):
    """Public response describing a logical resource and its current version."""

    resource_id: uuid.UUID
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    title: str
    resource_type: ResourceType
    original_filename: str | None = None
    original_url: str | None = None
    current_version_id: uuid.UUID | None = None
    acquisition_status: AcquisitionStatus | None = None
    ingestion_status: IngestionStatus | None = None
    processing_strategy: ProcessingStrategy | None = None
    duplicate: bool = False
    job_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class URLRegistrationResponse(BaseModel):
    """Response payload returned immediately after YouTube or website URL registration."""

    resource_id: uuid.UUID
    resource_type: ResourceType
    acquisition_status: AcquisitionStatus
    ingestion_status: IngestionStatus
    duplicate: bool
    acquisition_job_id: uuid.UUID | None = None


class ResourceVersionResponse(BaseModel):
    """Public summary of a resource version (excludes internal storage paths)."""

    model_config = ConfigDict(from_attributes=True)

    version_id: uuid.UUID
    resource_id: uuid.UUID
    version_number: int
    content_hash: str | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    acquisition_status: AcquisitionStatus
    ingestion_status: IngestionStatus
    processing_strategy: ProcessingStrategy
    limitations: list[str] = Field(default_factory=list)
    created_at: datetime


class ResourceArtifactSummary(BaseModel):
    """Public artifact metadata summary (no absolute filesystem paths)."""

    model_config = ConfigDict(from_attributes=True)

    artifact_id: uuid.UUID
    artifact_type: ArtifactType
    mime_type: str
    size_bytes: int
    language: str | None = None
    acquisition_method: str
    created_at: datetime


class ResourceStatusResponse(BaseModel):
    """Detailed acquisition and ingestion status payload for a resource."""

    resource_id: uuid.UUID
    resource_type: ResourceType
    acquisition_status: AcquisitionStatus
    ingestion_status: IngestionStatus
    duration_seconds: float | None = None
    media_available: bool
    transcript_available: bool
    processing_strategy: ProcessingStrategy
    limitations: list[str] = Field(default_factory=list)


class ResourceActionResponse(BaseModel):
    """Response payload for retry, refresh, cancel, and delete actions."""

    resource_id: uuid.UUID
    action: str
    status: str
    job_id: uuid.UUID | None = None
    detail: str


class JobResponse(BaseModel):
    """Public status of a persistent background job."""

    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    job_type: JobType
    status: JobStatus
    attempts: int
    max_retries: int
    cancel_requested: bool
    error_message: str | None = None


class VideoProcessingInput(BaseModel):
    """Unified downstream processing contract shared by uploaded and YouTube videos."""

    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    resource_type: ResourceType
    source_url: str | None = None
    media_available: bool
    transcript_available: bool
    video_storage_key: str | None = None
    transcript_storage_key: str | None = None
    duration_seconds: float | None = None
    resolution: Resolution | None = None
    fps: float | None = None
    has_audio: bool | None = None
    transcript_language: str | None = None
    requires_speech_to_text: bool
    processing_strategy: ProcessingStrategy
    acquisition_status: AcquisitionStatus
    ingestion_status: IngestionStatus
    provenance: dict[str, str | None] = Field(default_factory=dict)
    known_limitations: list[str] = Field(default_factory=list)
