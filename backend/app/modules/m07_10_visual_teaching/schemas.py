"""Typed contracts for Module 7.10 visual grounding, annotations, tracking, and progression."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.enums import (
    ActionLifecycleStatus,
    AnnotationLifecycleState,
    AnnotationType,
    GroundingOutcome,
    ProgressionDecision,
    TrackingStatus,
    VerificationStatus,
    VisualTeachingEventType,
)


class Point2D(BaseModel):
    """2D coordinate point in the declared coordinate system."""

    x: float
    y: float


class GroundingResult(BaseModel):
    """Resolved target location on an actual screen or camera frame."""

    grounding_id: str = Field(default_factory=lambda: f"grd_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = ""
    step_id: str = ""
    target_description: str
    target_entity_id: str = ""
    target_type: str = "UI_ELEMENT"
    bounding_box: BoundingBox | None = None
    polygon: list[Point2D] = Field(default_factory=list)
    landmarks: list[Point2D] = Field(default_factory=list)
    segmentation_reference: str | None = None
    coordinate_system: str = "FRAME_PX"
    grounding_method: str = "OCR_TEXT_MATCH"
    provider_name: str = "RapidOCR (ONNX CPU)"
    model_version: str = "1.0"
    confidence: float = 0.0
    evidence_references: list[str] = Field(default_factory=list)
    captured_at: float = Field(default_factory=time.time)
    grounded_at: float = Field(default_factory=time.time)
    visibility_status: GroundingOutcome = GroundingOutcome.INSUFFICIENT_EVIDENCE
    ambiguity_status: str = "NONE"
    limitations: list[str] = Field(default_factory=list)


class AnnotationSpecification(BaseModel):
    """Complete platform-independent annotation specification for any renderer."""

    annotation_id: str = Field(default_factory=lambda: f"ann_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = ""
    curriculum_version: str = "v1"
    graph_version: str = "v1"
    lesson_id: str = ""
    task_id: str = ""
    step_id: str = ""
    instruction_id: str = ""
    target_grounding_id: str = ""
    target_entity_id: str = ""
    annotation_type: AnnotationType
    bounding_box: BoundingBox | None = None
    anchor_points: list[Point2D] = Field(default_factory=list)
    polygon: list[Point2D] = Field(default_factory=list)
    path_points: list[Point2D] = Field(default_factory=list)
    coordinate_system: str = "FRAME_PX"
    instruction_text: str = ""
    language: str = "hi-IN"
    visual_style: dict[str, Any] = Field(default_factory=dict)
    priority: int = 1
    tracking_enabled: bool = True
    lifecycle_state: AnnotationLifecycleState = AnnotationLifecycleState.CREATED
    created_at: float = Field(default_factory=time.time)
    expires_at: float | None = None
    visibility_conditions: list[str] = Field(default_factory=list)
    completion_conditions: list[str] = Field(default_factory=list)
    removal_conditions: list[str] = Field(default_factory=list)
    verification_requirements: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    limitations: list[str] = Field(default_factory=list)


class AnnotationTrackingState(BaseModel):
    """Live tracking state keeping an annotation aligned to a moving target."""

    annotation_id: str
    target_entity_id: str = ""
    tracker_id: str = Field(default_factory=lambda: f"trk_{uuid.uuid4().hex[:8]}")
    source_id: str = "default_source"
    source_generation: int = 1
    initial_frame_id: str = ""
    latest_frame_id: str = ""
    initial_geometry: BoundingBox
    current_geometry: BoundingBox
    tracking_method: str = "TEMPLATE_MATCH_CV2"
    tracking_confidence: float = 1.0
    visibility_status: str = "VISIBLE"
    occlusion_status: str = "CLEAR"
    last_verified_at: float = Field(default_factory=time.time)
    last_updated_at: float = Field(default_factory=time.time)
    reacquisition_attempts: int = 0
    tracking_status: TrackingStatus = TrackingStatus.INITIALIZING
    limitations: list[str] = Field(default_factory=list)


class TeachingStepSpec(BaseModel):
    """Skill-agnostic step definition consumed by the closed-loop visual teacher."""

    step_id: str
    lesson_id: str = ""
    task_id: str = ""
    instruction_text: str
    target_description: str
    target_keywords: list[str] = Field(default_factory=list)
    expected_state: dict[str, Any] = Field(default_factory=dict)
    valid_alternatives: list[dict[str, Any]] = Field(default_factory=list)
    preferred_annotation_type: AnnotationType | None = None
    requires_procedure_order: bool = False
    guidance_path_hint: list[Point2D] = Field(default_factory=list)


class TeachingActionVerificationResult(BaseModel):
    """Structured expected-versus-observed verdict decoupled from action completion."""

    verification_id: str = Field(default_factory=lambda: f"ver_{uuid.uuid4().hex[:10]}")
    session_id: str
    step_id: str
    annotation_id: str = ""
    action_candidate_id: str = ""
    expected_state_id: str = ""
    observed_state_ids: list[str] = Field(default_factory=list)
    action_lifecycle_status: ActionLifecycleStatus = ActionLifecycleStatus.NOT_STARTED
    verification_status: VerificationStatus = VerificationStatus.INSUFFICIENT_EVIDENCE
    satisfied_criteria: list[str] = Field(default_factory=list)
    unsatisfied_criteria: list[str] = Field(default_factory=list)
    unobservable_criteria: list[str] = Field(default_factory=list)
    critical_failures: list[str] = Field(default_factory=list)
    detected_mistakes: list[str] = Field(default_factory=list)
    error_localization: BoundingBox | None = None
    valid_alternative: bool = False
    confidence: float = 0.0
    evidence_references: list[str] = Field(default_factory=list)
    verification_method: str = "PROVISIONAL_PROCEDURAL_COMPARATOR"
    verified_at: float = Field(default_factory=time.time)
    limitations: list[str] = Field(default_factory=list)


class MultimodalTeachingResponse(BaseModel):
    """Synchronized voice + annotation response emitted by the closed-loop tutor."""

    response_id: str = Field(default_factory=lambda: f"rsp_{uuid.uuid4().hex[:10]}")
    response_generation_id: int = 1
    session_id: str
    step_id: str
    instruction_id: str = Field(default_factory=lambda: f"ins_{uuid.uuid4().hex[:8]}")
    response_type: ProgressionDecision
    spoken_text: str = ""
    language: str = "hi-IN"
    annotation_specifications: list[AnnotationSpecification] = Field(default_factory=list)
    annotation_activation_events: list[str] = Field(default_factory=list)
    annotation_removal_events: list[str] = Field(default_factory=list)
    expected_action_id: str = ""
    verification_requirements: dict[str, Any] = Field(default_factory=dict)
    interruptible: bool = True
    created_at: float = Field(default_factory=time.time)
    expires_at: float | None = None
    evidence_references: list[str] = Field(default_factory=list)


class VisualTeachingEvent(BaseModel):
    """Ordered, correlation-tracked event emitted across the closed-loop pipeline."""

    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:10]}")
    event_type: VisualTeachingEventType
    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    step_id: str = ""
    annotation_id: str = ""
    sequence_number: int = 0
    timestamp: float = Field(default_factory=time.time)
    correlation_id: str = ""
    causation_id: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)


class DisplayGeometry(BaseModel):
    """Desktop monitor/window geometry accounting for DPI scaling and multi-monitor offsets."""

    capture_width: int
    capture_height: int
    window_x: float = 0.0
    window_y: float = 0.0
    window_width: float = 0.0
    window_height: float = 0.0
    dpi_scale: float = 1.0


class VideoDisplayGeometry(BaseModel):
    """Camera/video viewport mapping accounting for aspect ratio, mirroring, and rotation."""

    video_width: int
    video_height: int
    display_width: float
    display_height: float
    mirrored: bool = False
    rotation_degrees: int = 0
    object_fit: str = "contain"
