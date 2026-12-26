"""Typed enumerations for Module 3 resource management and acquisition."""

from __future__ import annotations

from enum import StrEnum


class ResourceType(StrEnum):
    """Supported logical learning resource categories."""

    PDF = "PDF"
    IMAGE = "IMAGE"
    AUDIO = "AUDIO"
    VIDEO = "VIDEO"
    TEXT = "TEXT"
    MARKDOWN = "MARKDOWN"
    YOUTUBE = "YOUTUBE"
    WEBSITE = "WEBSITE"


class ArtifactType(StrEnum):
    """Types of stored artifacts attached to a resource version."""

    ORIGINAL_FILE = "ORIGINAL_FILE"
    VIDEO_MEDIA = "VIDEO_MEDIA"
    AUDIO_MEDIA = "AUDIO_MEDIA"
    TRANSCRIPT = "TRANSCRIPT"
    SUBTITLE = "SUBTITLE"
    METADATA = "METADATA"


class CaptionSourceType(StrEnum):
    """Provenance category for timestamped caption segments."""

    MANUAL_CAPTION = "manual_caption"
    AUTO_GENERATED = "auto_generated"
    TRANSLATED_CAPTION = "translated_caption"
    UNKNOWN = "unknown"


class AcquisitionStatus(StrEnum):
    """Status of retrieving or accepting raw resource artifacts."""

    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    FETCHING_METADATA = "FETCHING_METADATA"
    ACQUIRING = "ACQUIRING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class IngestionStatus(StrEnum):
    """Status of downstream AI understanding/ingestion (separate from acquisition)."""

    WAITING_FOR_ACQUISITION = "WAITING_FOR_ACQUISITION"
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ProcessingStrategy(StrEnum):
    """Recommended downstream Module 4 processing pipeline."""

    DOCUMENT_PROCESSING = "DOCUMENT_PROCESSING"
    IMAGE_PROCESSING = "IMAGE_PROCESSING"
    AUDIO_TRANSCRIPTION = "AUDIO_TRANSCRIPTION"
    TEXT_PROCESSING = "TEXT_PROCESSING"
    DENSE_ADAPTIVE_MULTIMODAL = "DENSE_ADAPTIVE_MULTIMODAL"
    ADAPTIVE_MULTIMODAL = "ADAPTIVE_MULTIMODAL"
    SEGMENTED_MULTIMODAL = "SEGMENTED_MULTIMODAL"
    TRANSCRIPT_ONLY = "TRANSCRIPT_ONLY"
    WEBSITE_PROCESSING = "WEBSITE_PROCESSING"
    UNAVAILABLE = "UNAVAILABLE"


class JobType(StrEnum):
    """Persistent background job categories."""

    YOUTUBE_ACQUISITION = "YOUTUBE_ACQUISITION"
    WEBSITE_INGESTION = "WEBSITE_INGESTION"
    RESOURCE_INGESTION = "RESOURCE_INGESTION"


class JobStatus(StrEnum):
    """Lifecycle status of a persistent background job."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
