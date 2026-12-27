"""Typed contracts for Module 7.9 adaptive multimodal perception."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m07_9_perception.enums import (
    ExecutionPriority,
    FreshnessStatus,
    ObservationType,
    PerceptionCapability,
    QuestionDependency,
    SourceType,
)


class BoundingBox(BaseModel):
    """Axis-aligned rectangle in a declared frame coordinate system."""

    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(ge=0)
    y2: int = Field(ge=0)

    def width(self) -> int:
        """
        Input:
            None (uses `x1` and `x2` on this instance).

        Processing:
            1. Compute non-negative horizontal span `max(0, x2 - x1)`.

        Output:
            int:
                Rectangle width in pixels.

        Edge Cases Considered:
            - Clamps inverted or degenerate coordinates to zero.
        """
        return max(0, self.x2 - self.x1)

    def height(self) -> int:
        """
        Input:
            None (uses `y1` and `y2` on this instance).

        Processing:
            1. Compute non-negative vertical span `max(0, y2 - y1)`.

        Output:
            int:
                Rectangle height in pixels.

        Edge Cases Considered:
            - Clamps inverted or degenerate coordinates to zero.
        """
        return max(0, self.y2 - self.y1)

    def area(self) -> int:
        """
        Input:
            None.

        Processing:
            1. Multiply clamped width and height.

        Output:
            int:
                Rectangle area in square pixels.

        Edge Cases Considered:
            - Zero-width or zero-height boxes safely yield area zero.
        """
        return self.width() * self.height()


class FrameQualityMetadata(BaseModel):
    """Lightweight image quality metrics computed prior to expensive perception."""

    sharpness_laplacian: float = 0.0
    brightness_mean: float = 0.0
    motion_mad: float = 0.0
    is_blurry: bool = False
    is_too_dark: bool = False
    is_stable: bool = True


class VisualFrame(BaseModel):
    """Device-agnostic metadata descriptor for any screen, camera, or uploaded frame."""

    session_id: str
    source_id: str = "default_source"
    source_type: SourceType = SourceType.DESKTOP_SCREEN
    source_generation: int = 1
    frame_id: str = Field(default_factory=lambda: f"frm_{uuid.uuid4().hex[:12]}")
    sequence_number: int = 0
    captured_at: float = Field(default_factory=time.time)
    received_at: float = Field(default_factory=time.time)
    width: int = 0
    height: int = 0
    image_reference: str = "in_memory"
    encoding_format: str = "RGB"
    rotation: int = 0
    coordinate_system: str = "FRAME_PX"
    transformation_metadata: dict[str, Any] = Field(default_factory=dict)
    quality_metadata: FrameQualityMetadata = Field(default_factory=FrameQualityMetadata)


class OCRRegionResult(BaseModel):
    """Single detected and optionally recognized text region in original frame space."""

    region_id: str = Field(default_factory=lambda: f"reg_{uuid.uuid4().hex[:10]}")
    bbox: BoundingBox
    text: str = ""
    detection_confidence: float = 0.0
    recognition_confidence: float = 0.0
    language: str = "und"


class OCRRegionState(BaseModel):
    """Session-scoped cached OCR state for one spatially bounded region."""

    region_id: str
    session_id: str
    source_id: str
    source_generation: int
    frame_id: str
    region_bbox: BoundingBox
    region_hash: str
    recognized_text: str
    language: str = "und"
    recognition_confidence: float = 0.0
    detection_confidence: float = 0.0
    provider_name: str
    model_version: str
    observed_at: float
    last_verified_at: float
    last_updated_at: float
    is_stale: bool = False
    coordinate_system: str = "FRAME_PX"
    transformation_metadata: dict[str, Any] = Field(default_factory=dict)


class ChangeAnalysisResult(BaseModel):
    """Output of lightweight frame-to-frame difference and scroll/scene detection."""

    has_meaningful_change: bool
    is_cursor_only: bool = False
    is_full_scene_change: bool = False
    is_scroll_detected: bool = False
    changed_area_ratio: float = 0.0
    global_mad: float = 0.0
    changed_regions: list[BoundingBox] = Field(default_factory=list)
    latency_ms: float = 0.0


class PerceptionPlan(BaseModel):
    """Explicit capability selection plan emitted by the dynamic perception router."""

    plan_id: str = Field(default_factory=lambda: f"pln_{uuid.uuid4().hex[:10]}")
    session_id: str
    frame_id: str
    source_type: SourceType
    learning_objective: str = ""
    required_capabilities: list[PerceptionCapability] = Field(default_factory=list)
    optional_capabilities: list[PerceptionCapability] = Field(default_factory=list)
    required_regions: list[BoundingBox] = Field(default_factory=list)
    execution_priority: ExecutionPriority = ExecutionPriority.NORMAL
    maximum_latency_budget_ms: float = 500.0
    freshness_requirements: dict[str, float] = Field(default_factory=dict)
    dependency_requirements: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    expected_output_features: list[str] = Field(default_factory=list)
    fallback_policy: str = "RETURN_UNAVAILABLE_NO_MOCK"
    limitations: list[str] = Field(default_factory=list)


class QuestionRoutingDecision(BaseModel):
    """Routing decision for whether a learner's voice question must wait for OCR."""

    dependency: QuestionDependency
    must_wait_for_ocr: bool
    can_answer_immediately: bool
    required_capabilities: list[PerceptionCapability] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)


class FreshObservation(BaseModel):
    """Asynchronous partial observation with strict provenance and freshness tracking."""

    observation_id: str = Field(default_factory=lambda: f"obs_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_id: str
    source_generation: int
    frame_id: str
    sequence_number: int = 0
    observation_type: ObservationType
    captured_at: float
    processed_at: float = Field(default_factory=time.time)
    provider_name: str
    provider_version: str = "1.0"
    observed_features: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    freshness_status: FreshnessStatus = FreshnessStatus.FRESH
    limitations: list[str] = Field(default_factory=list)


class AggregatedObservedState(BaseModel):
    """Merged freshness-aware state consumed by verification and teaching layers."""

    session_id: str
    source_id: str
    source_generation: int
    latest_frame_id: str = ""
    visible_text: list[str] = Field(default_factory=list)
    regions: list[OCRRegionState] = Field(default_factory=list)
    feature_freshness: dict[str, FreshnessStatus] = Field(default_factory=dict)
    observed_features: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    unavailable_capabilities: list[str] = Field(default_factory=list)
    verification_evidence_available: bool = False
    rejected_stale_count: int = 0
    updated_at: float = Field(default_factory=time.time)
