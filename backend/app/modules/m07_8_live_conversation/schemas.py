"""Pydantic v2 contracts for persistent live sessions, context snapshots, and arbitration."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m07_8_live_conversation.enums import (
    ConnectionState,
    LearnerAudioState,
    LearningState,
    SpeechPriority,
    SpeechSourceType,
    TutorAudioState,
    UtteranceKind,
    VisualObservationState,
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
        - Uses timezone-aware UTC.
    """
    return datetime.now(UTC)


class LiveSession(BaseModel):
    """Persistent live session maintaining independent audio/visual/learning dimensions."""

    session_id: str
    learner_id: str = "demo_learner"
    goal_id: str = "demo_goal"
    lesson_id: str = "demo_ppt_object_animations"
    current_step_id: str = "open_animations_tab"
    preferred_language: str = "hi-IN"
    media_source_type: str = "DESKTOP_SCREEN"

    connection_state: ConnectionState = ConnectionState.CONNECTING
    learner_audio_state: LearnerAudioState = LearnerAudioState.SILENT
    tutor_audio_state: TutorAudioState = TutorAudioState.IDLE
    visual_observation_state: VisualObservationState = VisualObservationState.INACTIVE
    learning_state: LearningState = LearningState.WAITING_FOR_ACTION

    stt_connection_status: str = "IDLE"
    tts_connection_status: str = "IDLE"

    active_turn_id: str | None = None
    active_response_id: str | None = None
    response_generation_id: int = 0

    latest_observed_state_id: str | None = None
    latest_action_id: str | None = None
    latest_verification_id: str | None = None
    pending_interventions: list[str] = Field(default_factory=list)
    last_delivered_instruction: str = ""

    created_at: datetime = Field(default_factory=_utc_now)
    last_activity_at: datetime = Field(default_factory=_utc_now)
    is_active: bool = True


class SharedMultimodalContext(BaseModel):
    """Timestamp-synchronized context snapshot shared between voice and visual loops."""

    session_id: str
    learner_id: str
    lesson_id: str
    current_step_id: str
    latest_user_transcript: str = ""
    recent_conversation_turns: list[dict[str, str]] = Field(default_factory=list)
    latest_observed_state: dict[str, Any] = Field(default_factory=dict)
    recent_semantic_transitions: list[dict[str, Any]] = Field(default_factory=list)
    expected_state: dict[str, Any] = Field(default_factory=dict)
    verification_result: dict[str, Any] = Field(default_factory=dict)
    last_delivered_instruction: str = ""
    visual_context_timestamp: float | None = None
    audio_context_timestamp: float | None = None
    context_version: int = 0
    limitations: list[str] = Field(default_factory=list)


class ResponseEnvelope(BaseModel):
    """Generation-tagged tutor response enabling safe barge-in cancellation."""

    response_id: str = Field(default_factory=lambda: f"rsp_{uuid.uuid4().hex[:10]}")
    generation_id: int
    session_id: str
    turn_id: str | None = None
    source_type: SpeechSourceType
    text: str
    status: str = "ACTIVE"
    created_at: datetime = Field(default_factory=_utc_now)


class SpeechRequestItem(BaseModel):
    """Single item competing inside the unified SpeechArbiter."""

    request_id: str = Field(default_factory=lambda: f"spk_{uuid.uuid4().hex[:10]}")
    session_id: str
    source_type: SpeechSourceType
    priority: SpeechPriority
    text: str
    required_context_version: int | None = None
    step_id: str | None = None
    evidence_references: list[str] = Field(default_factory=list)
    expires_at_ms: float | None = None


class TurnDecision(BaseModel):
    """Semantic turn detection outcome for a partial or final learner utterance."""

    kind: UtteranceKind
    should_trigger_response: bool
    should_interrupt_tutor: bool
    suggested_wait_ms: int = 0
    reason: str


class InterruptionResult(BaseModel):
    """Structured result emitted when interrupting active tutor speech."""

    interrupted: bool
    cancelled_response_id: str | None = None
    new_generation_id: int
    flushed_queued_items: int = 0
    latency_ms: float = 0.0
    reason: str = ""
