"""Typed interfaces and request/result models for metadata, media, and transcript acquisition."""

from __future__ import annotations

import uuid
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from backend.app.modules.m03_resources.enums import AcquisitionStatus, CaptionSourceType
from backend.app.modules.m03_resources.schemas import RemoteVideoMetadata, TranscriptSegment


class MediaAcquisitionRequest(BaseModel):
    """Input contract for authorized video media acquisition."""

    resource_version_id: uuid.UUID
    source_url: str
    is_authorized: bool = False
    max_duration_seconds: int = Field(..., ge=1)
    max_size_bytes: int = Field(..., ge=1)
    preferred_max_resolution: int = Field(default=720, ge=240)
    temp_storage_key: str


class MediaAcquisitionResult(BaseModel):
    """Outcome of attempting authorized video media acquisition."""

    status: AcquisitionStatus
    temp_storage_key: str | None = None
    actual_size_bytes: int | None = None
    mime_type: str | None = None
    acquisition_method: str = "none"
    source_reference: str | None = None
    error_message: str | None = None


class TranscriptAcquisitionRequest(BaseModel):
    """Input contract for authorized transcript/caption acquisition."""

    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    video_id: str
    preferred_languages: list[str] = Field(default_factory=list)


class TranscriptAcquisitionResult(BaseModel):
    """Outcome of attempting authorized caption/transcript acquisition."""

    status: AcquisitionStatus
    language: str | None = None
    source_type: CaptionSourceType = CaptionSourceType.UNKNOWN
    raw_format: str | None = None
    raw_content: str | None = None
    segments: list[TranscriptSegment] = Field(default_factory=list)
    acquisition_method: str = "none"
    error_message: str | None = None


@runtime_checkable
class YouTubeMetadataProvider(Protocol):
    """Interface for fetching permitted YouTube video metadata."""

    async def fetch_video_metadata(self, video_id: str) -> RemoteVideoMetadata:
        """
        Input:
            video_id (str):
                Validated 11-character YouTube video identifier.

        Processing:
            1. Retrieve available video metadata through a permitted mechanism.

        Output:
            RemoteVideoMetadata:
                Structured remote metadata with explicit provenance.

        Edge Cases Considered:
            - Raises ProviderError or ProviderTimeoutError on failure or rate limit.
        """
        ...


@runtime_checkable
class MediaAcquisitionProvider(Protocol):
    """Interface for acquiring authorized video media into temporary storage."""

    async def acquire_video(
        self,
        request: MediaAcquisitionRequest,
    ) -> MediaAcquisitionResult:
        """
        Input:
            request (MediaAcquisitionRequest):
                Authorized acquisition request with limits and temporary destination key.

        Processing:
            1. Acquire permitted video media while enforcing size/duration limits.

        Output:
            MediaAcquisitionResult:
                Result containing status, temporary key, and provenance.

        Edge Cases Considered:
            - Refuses acquisition when `is_authorized` is False.
        """
        ...


@runtime_checkable
class TranscriptAcquisitionProvider(Protocol):
    """Interface for acquiring permitted captions or transcripts."""

    async def acquire_transcript(
        self,
        request: TranscriptAcquisitionRequest,
    ) -> TranscriptAcquisitionResult:
        """
        Input:
            request (TranscriptAcquisitionRequest):
                Transcript acquisition request with video ID and language preferences.

        Processing:
            1. Fetch legitimately accessible captions without auto-translation.

        Output:
            TranscriptAcquisitionResult:
                Result containing raw subtitle content, parsed segments, and origin.

        Edge Cases Considered:
            - Returns UNAVAILABLE cleanly when no captions exist.
        """
        ...
