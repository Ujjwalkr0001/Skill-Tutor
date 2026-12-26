"""Pydantic v2 data contracts for Module 4 evidence, frames, features, and candidates."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from backend.app.modules.m04_ingestion.enums import (
    CalibrationStatus,
    CandidateType,
    ConfidenceType,
    EvidenceModality,
    EvidenceQualityState,
    FeatureType,
    IngestionOutcomeStatus,
)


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
        - Uses timezone-aware UTC rather than deprecated naive `utcnow()`.
    """
    return datetime.now(UTC)


class ExtractionPlan(BaseModel):
    """Validated plan specifying which extraction operations run for a resource."""

    resource_domain: str = "general"
    required_operations: list[str] = Field(default_factory=list)
    optional_operations: list[str] = Field(default_factory=list)
    disabled_operations: list[str] = Field(default_factory=list)
    selected_providers: dict[str, str] = Field(default_factory=dict)
    expected_evidence: list[str] = Field(default_factory=list)
    frame_sampling_strategy: str = "none"
    unsupported_capabilities: list[str] = Field(default_factory=list)


class ImageQualityMetadata(BaseModel):
    """Quality metrics computed deterministically for an image or video frame."""

    width: int
    height: int
    sharpness_score: float | None = None
    is_blurred: bool | None = None
    is_low_resolution: bool = False
    is_corrupted: bool = False
    quality_state: EvidenceQualityState = EvidenceQualityState.AVAILABLE
    limitations: list[str] = Field(default_factory=list)


class DetectedObject(BaseModel):
    """Structured object detection observation with explicit coordinate system."""

    object_id: str
    label: str
    bounding_box: tuple[float, float, float, float]
    normalized_box: tuple[float, float, float, float] | None = None
    coordinate_space: str = "original_image_pixels"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    frame_id: str | None = None
    provider: str
    model_version: str


class LandmarkPoint(BaseModel):
    """Individual hand or body landmark coordinate."""

    landmark_id: str
    x: float
    y: float
    z: float | None = None
    visibility: float | None = Field(default=None, ge=0.0, le=1.0)


class LandmarkDetection(BaseModel):
    """Collection of landmarks for one detected hand or body pose."""

    entity_id: str
    landmark_type: str
    points: list[LandmarkPoint] = Field(default_factory=list)
    coordinate_system: str = "normalized_image"
    frame_id: str | None = None
    provider: str
    model_version: str


class OCRBlock(BaseModel):
    """Extracted visible text block with optional bounding box and confidence."""

    text: str
    bounding_box: tuple[float, float, float, float] | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    language: str | None = None
    reading_order: int = 0


class ReferenceFrame(BaseModel):
    """Selected reference video frame metadata and transformation history."""

    frame_id: str
    resource_version_id: uuid.UUID
    timestamp_ms: int = Field(..., ge=0)
    storage_key: str | None = None
    original_width: int | None = None
    original_height: int | None = None
    processed_width: int | None = None
    processed_height: int | None = None
    frame_hash: str | None = None
    sampling_reason: str = "fixed_interval"
    scene_id: str | None = None
    transformation_metadata: dict[str, float | int | str] = Field(default_factory=dict)
    quality_metadata: ImageQualityMetadata | None = None


class ReferenceFeatureState(BaseModel):
    """Reusable reference feature state compatible with future live ObservedFeatureState."""

    feature_state_id: str
    resource_version_id: uuid.UUID
    frame_ids: list[str] = Field(default_factory=list)
    feature_type: FeatureType
    detected_objects: list[DetectedObject] = Field(default_factory=list)
    landmarks: list[LandmarkDetection] = Field(default_factory=list)
    segmentation_references: list[str] = Field(default_factory=list)
    contours: list[dict[str, float | int | str]] = Field(default_factory=list)
    spatial_measurements: dict[str, float] = Field(default_factory=dict)
    temporal_measurements: dict[str, float] = Field(default_factory=dict)
    visible_text: list[str] = Field(default_factory=list)
    application_context: dict[str, str | list[str]] = Field(default_factory=dict)
    coordinate_system: str = "original_image_pixels"
    units: str = "pixels"
    calibration_status: CalibrationStatus = CalibrationStatus.UNCALIBRATED_PIXELS
    provider_metadata: dict[str, str] = Field(default_factory=dict)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class SourceArtifact(BaseModel):
    """Normalized unit of extracted, source-grounded multimodal evidence."""

    artifact_id: str
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    artifact_type: str
    modality: EvidenceModality
    original_text: str | None = None
    translated_text: str | None = None
    visual_description: str | None = None
    source_locator: str
    page_number: int | None = None
    start_timestamp_ms: int | None = Field(default=None, ge=0)
    end_timestamp_ms: int | None = Field(default=None, ge=0)
    frame_ids: list[str] = Field(default_factory=list)
    feature_state_ids: list[str] = Field(default_factory=list)
    parent_artifact_id: str | None = None
    extraction_method: str
    provider_name: str
    model_version: str = "deterministic"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_type: ConfidenceType = ConfidenceType.UNAVAILABLE
    evidence_quality: EvidenceQualityState = EvidenceQualityState.AVAILABLE
    limitations: list[str] = Field(default_factory=list)
    processing_version: str = "m04-v1.0.0"
    created_at: datetime = Field(default_factory=_utc_now)


class AlignedEvidenceGroup(BaseModel):
    """Group connecting spoken/written instructions with corresponding visual evidence."""

    evidence_group_id: str
    resource_version_id: uuid.UUID
    artifact_ids: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    feature_state_ids: list[str] = Field(default_factory=list)
    start_timestamp_ms: int | None = None
    end_timestamp_ms: int | None = None
    alignment_method: str
    alignment_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class ProceduralCandidate(BaseModel):
    """Unvalidated candidate procedural item prepared for Module 6 graph construction."""

    candidate_id: str
    resource_version_id: uuid.UUID
    candidate_type: CandidateType
    description: str
    referenced_entities: list[str] = Field(default_factory=list)
    candidate_preconditions: list[str] = Field(default_factory=list)
    candidate_outcomes: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    extraction_method: str = "rule_based"
    validation_status: str = "UNVALIDATED_CANDIDATE"
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class IngestionResult(BaseModel):
    """Summary outcome returned after executing the Module 4 ingestion pipeline."""

    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    job_id: uuid.UUID | None = None
    processing_status: IngestionOutcomeStatus
    artifact_count: int = 0
    reference_frame_count: int = 0
    feature_state_count: int = 0
    evidence_group_count: int = 0
    procedural_candidate_count: int = 0
    completed_operations: list[str] = Field(default_factory=list)
    failed_operations: list[str] = Field(default_factory=list)
    unsupported_operations: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    processing_duration_ms: float = 0.0
    processing_version: str = "m04-v1.0.0"
