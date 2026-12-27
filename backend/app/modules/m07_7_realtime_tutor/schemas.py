"""Universal device- and skill-independent Pydantic v2 contracts for Module 7.7."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m07_7_realtime_tutor.enums import (
    ActionLifecycle,
    CorrectnessState,
    DeviationSeverity,
    EventPriority,
    EventType,
    InterventionType,
    LearnerIntent,
    MediaSourceType,
)


def _utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp.

    Edge Cases Considered:
        - Avoids naive datetime objects.
    """
    return datetime.now(UTC)


class VisualFrame(BaseModel):
    """Common frame contract produced by desktop, mobile, browser, camera, or replay."""

    frame_id: str = Field(default_factory=lambda: f"frm_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_id: str
    source_type: MediaSourceType
    sequence_number: int = Field(..., ge=0)
    captured_at: float
    received_at: float
    width: int = Field(..., ge=1)
    height: int = Field(..., ge=1)
    pixel_format: str = "RGB"
    frame_data_reference: str | None = None
    capture_metadata: dict[str, Any] = Field(default_factory=dict)
    transformation_metadata: dict[str, Any] = Field(default_factory=dict)
    quality_metadata: dict[str, Any] = Field(default_factory=dict)


class RealtimeEvent(BaseModel):
    """Envelope flowing through the bounded priority-aware RealtimeEventBus."""

    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:10]}")
    event_type: EventType
    session_id: str
    source_id: str = "system"
    sequence_number: int = 0
    occurred_at: float
    received_at: float
    correlation_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    causation_id: str | None = None
    priority: EventPriority = EventPriority.VISUAL_FRAME
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)


class CapabilityDescriptor(BaseModel):
    """Registry descriptor declaring what a perception capability genuinely supports."""

    capability_id: str
    supported_input_types: list[MediaSourceType] = Field(default_factory=list)
    supported_feature_types: list[str] = Field(default_factory=list)
    output_schema: str
    estimated_latency_ms: float = 0.0
    hardware_requirements: str = "CPU"
    provider: str
    model_version: str
    availability: bool = True
    limitations: list[str] = Field(default_factory=list)


class UniversalObservedState(BaseModel):
    """Skill-independent observed state (no PowerPoint-specific top-level fields)."""

    observed_state_id: str = Field(default_factory=lambda: f"obs_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_id: str
    observed_at: float
    detected_entities: list[str] = Field(default_factory=list)
    entity_relationships: list[dict[str, str]] = Field(default_factory=list)
    semantic_attributes: dict[str, Any] = Field(default_factory=dict)
    spatial_features: dict[str, Any] = Field(default_factory=dict)
    temporal_features: dict[str, Any] = Field(default_factory=dict)
    functional_features: dict[str, Any] = Field(default_factory=dict)
    visible_text: list[str] = Field(default_factory=list)
    application_context: str = "UNKNOWN"
    observed_action_candidates: list[str] = Field(default_factory=list)
    supporting_frame_ids: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    observation_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence_type: str = "heuristic"
    observation_quality: str = "STANDARD"
    limitations: list[str] = Field(default_factory=list)
    provider_metadata: dict[str, str] = Field(default_factory=dict)
    processing_version: str = "m07_7-v1.0.0"


class StateTransition(BaseModel):
    """Semantic change detected between two stabilized observations."""

    transition_id: str = Field(default_factory=lambda: f"trn_{uuid.uuid4().hex[:10]}")
    session_id: str
    previous_state_id: str | None = None
    current_state_id: str
    transition_type: str
    changed_attributes: dict[str, dict[str, Any]] = Field(default_factory=dict)
    added_entities: list[str] = Field(default_factory=list)
    removed_entities: list[str] = Field(default_factory=list)
    modified_relationships: list[dict[str, str]] = Field(default_factory=list)
    spatial_changes: dict[str, Any] = Field(default_factory=dict)
    temporal_changes: dict[str, Any] = Field(default_factory=dict)
    candidate_actions: list[str] = Field(default_factory=list)
    transition_started_at: float
    transition_detected_at: float
    supporting_evidence: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class ActionCandidate(BaseModel):
    """Causally inferred learner action candidate."""

    action_candidate_id: str = Field(default_factory=lambda: f"act_{uuid.uuid4().hex[:10]}")
    session_id: str
    candidate_action_type: str
    candidate_action_description: str
    related_step_ids: list[str] = Field(default_factory=list)
    candidate_intent: LearnerIntent = LearnerIntent.UNKNOWN
    involved_entities: list[str] = Field(default_factory=list)
    started_at: float
    last_observed_at: float
    lifecycle: ActionLifecycle = ActionLifecycle.NOT_STARTED
    supporting_transition_ids: list[str] = Field(default_factory=list)
    supporting_frame_ids: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    candidate_completion_conditions: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class ActionCompletionResult(BaseModel):
    """Evidence-backed completion evaluation separating incomplete vs completed states."""

    action_id: str
    is_completed: bool
    lifecycle: ActionLifecycle
    satisfied_conditions: list[str] = Field(default_factory=list)
    missing_conditions: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class DeviationState(BaseModel):
    """Tracks persistence and self-correction status of a detected deviation."""

    deviation_id: str = Field(default_factory=lambda: f"dev_{uuid.uuid4().hex[:10]}")
    session_id: str
    step_id: str
    related_action_id: str | None = None
    deviation_type: str
    violated_condition_ids: list[str] = Field(default_factory=list)
    first_detected_at: float
    last_detected_at: float
    duration_ms: float = 0.0
    supporting_evidence: list[str] = Field(default_factory=list)
    severity: DeviationSeverity = DeviationSeverity.LOW
    persistence_count: int = 1
    self_correction_candidate: bool = False
    intervention_status: str = "PENDING"
    limitations: list[str] = Field(default_factory=list)


class TemporalVerificationResult(BaseModel):
    """Verification result combining action lifecycle with expected condition checks."""

    verification_id: str = Field(default_factory=lambda: f"ver_{uuid.uuid4().hex[:10]}")
    session_id: str
    step_id: str
    action_id: str | None = None
    action_lifecycle: ActionLifecycle = ActionLifecycle.UNKNOWN
    verdict: CorrectnessState = CorrectnessState.NOT_EVALUATED
    satisfied_conditions: list[str] = Field(default_factory=list)
    violated_conditions: list[str] = Field(default_factory=list)
    unverified_conditions: list[str] = Field(default_factory=list)
    detected_deviations: list[DeviationState] = Field(default_factory=list)
    valid_alternative_candidates: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    observation_limitations: list[str] = Field(default_factory=list)
    recommended_intervention_candidates: list[InterventionType] = Field(default_factory=list)
    verified_at: float = 0.0


class InterventionDecision(BaseModel):
    """Explicit speech/silence decision consumed by InterventionScheduler."""

    intervention_id: str = Field(default_factory=lambda: f"int_{uuid.uuid4().hex[:10]}")
    session_id: str
    related_step_id: str
    related_action_id: str | None = None
    trigger_event_id: str = ""
    intervention_type: InterventionType = InterventionType.WAIT
    should_speak: bool = False
    priority: int = 5
    reason_codes: list[str] = Field(default_factory=list)
    earliest_delivery_at: float = 0.0
    expiration_at: float | None = None
    cancellation_conditions: list[str] = Field(default_factory=list)
    required_state_version: int = 0
    required_evidence: list[str] = Field(default_factory=list)
    feedback_context: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)


class PreparedResponse(BaseModel):
    """Speculatively prepared next-step response gated on actual completion evidence."""

    prepared_response_id: str = Field(default_factory=lambda: f"prep_{uuid.uuid4().hex[:10]}")
    session_id: str
    current_step_id: str
    candidate_next_step_id: str
    required_completion_conditions: dict[str, Any] = Field(default_factory=dict)
    required_state_version: int = 0
    response_text: str
    audio_reference: str | None = None
    generation_status: str = "READY"
    created_at: datetime = Field(default_factory=_utc_now)
    expires_at: float
    provider_metadata: dict[str, str] = Field(default_factory=dict)


class AnnotationSample(BaseModel):
    """Human-annotated or explicitly synthetic evaluation event window."""

    session_id: str
    action_id: str
    action_type: str
    action_start_timestamp: float
    action_completion_timestamp: float | None = None
    expected_state: dict[str, Any] = Field(default_factory=dict)
    observed_outcome: dict[str, Any] = Field(default_factory=dict)
    ground_truth_verdict: CorrectnessState = CorrectnessState.NOT_EVALUATED
    mistake_start_timestamp: float | None = None
    mistake_confirmation_timestamp: float | None = None
    self_correction_timestamp: float | None = None
    acceptable_intervention_window_start: float | None = None
    acceptable_intervention_window_end: float | None = None
    expected_intervention_type: InterventionType = InterventionType.WAIT
    acceptable_alternative_interventions: list[InterventionType] = Field(default_factory=list)
    should_remain_silent: bool = False
    is_synthetic: bool = True
    annotation_reason: str = ""
