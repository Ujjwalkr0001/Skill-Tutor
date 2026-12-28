"""Pydantic v2 contracts for Module 7.5 real-time PowerPoint AI Tutor MVP."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from backend.app.modules.m06_graph.schemas import ActionSpecification, ExpectedState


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


class VerificationVerdict(StrEnum):
    """Possible outcomes comparing ObservedState against ExpectedState."""

    CORRECT = "CORRECT"
    INCORRECT = "INCORRECT"
    IN_PROGRESS = "IN_PROGRESS"
    UNCERTAIN = "UNCERTAIN"


class ActivityStatus(StrEnum):
    """Honest runtime status values displayed in the Sarvam Live Activity panel."""

    NOT_CONFIGURED = "NOT_CONFIGURED"
    READY = "READY"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    PLAYING = "PLAYING"
    FAILED = "FAILED"
    UNAVAILABLE = "UNAVAILABLE"


class ProviderActivity(BaseModel):
    """Real execution record for a Sarvam AI or local perception call."""

    activity_id: str
    session_id: str
    provider_name: str
    product_name: str
    model_identifier: str
    operation: str
    status: ActivityStatus
    started_at: datetime = Field(default_factory=_utc_now)
    completed_at: datetime | None = None
    latency_ms: float | None = None
    language: str | None = None
    output_preview: str = ""
    error_code: str | None = None


class ObservedState(BaseModel):
    """Structured state extracted dynamically from an actual captured screen frame."""

    observation_id: str
    session_id: str
    captured_at: datetime = Field(default_factory=_utc_now)
    application_name: str = "UNKNOWN"
    active_ui_tab: str = "UNCERTAIN"
    visible_text: list[str] = Field(default_factory=list)
    visible_ui_elements: list[str] = Field(default_factory=list)
    selected_objects: list[str] = Field(default_factory=list)
    observed_action_candidates: list[str] = Field(default_factory=list)
    current_application_state: str = ""
    supporting_evidence: list[str] = Field(default_factory=list)
    observation_method: str = "LOCAL_OCR_RAPIDOCR"
    provider_name: str = "RapidOCR (ONNX CPU)"
    model_identifier: str = "rapidocr-onnxruntime"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    ocr_latency_ms: float = 0.0
    tab_scores: dict[str, int] = Field(default_factory=dict)
    ocr_boxes: list[dict[str, object]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class VerificationResult(BaseModel):
    """Structured verdict produced by comparing ExpectedState with ObservedState."""

    verdict: VerificationVerdict
    expected_state_summary: str
    observed_state_summary: str
    mistake: str | None = None
    discrepancies: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    next_action: str = "WAIT_FOR_ACTION"
    limitations: list[str] = Field(default_factory=list)


class TutorFeedback(BaseModel):
    """Concise native-language corrective or encouraging tutor response."""

    verdict: VerificationVerdict
    mistake_description: str = ""
    corrective_instruction: str = ""
    spoken_feedback: str
    pedagogical_action: str
    advance_step: bool = False
    reasoning_provider: str = "deterministic"
    reasoning_model: str = "rule-based"
    reasoning_latency_ms: float = 0.0


class DemoStep(BaseModel):
    """Single practical step backed by Module 6 ExpectedState & ActionSpecification."""

    step_index: int
    step_id: str
    title: str
    instruction: str
    hindi_instruction: str
    expected_state: ExpectedState
    action_specification: ActionSpecification


class DemoLesson(BaseModel):
    """Explicitly labeled demonstration lesson fixture for Checkpoint 2."""

    lesson_id: str
    skill_name: str
    module_title: str
    lesson_title: str
    practical_task_title: str
    learning_objective: str
    source_label: str = "DEMO_FIXTURE (Explicitly labeled for Sarvam Checkpoint 2)"
    steps: list[DemoStep] = Field(default_factory=list)


class DemoSessionState(BaseModel):
    """In-memory runtime state of an active tutoring session."""

    session_id: str
    language: str = "hi-IN"
    current_step_index: int = 0
    completed_step_ids: list[str] = Field(default_factory=list)
    last_observed_state: ObservedState | None = None
    last_verification: VerificationResult | None = None
    last_feedback: TutorFeedback | None = None
    last_audio_base64: str | None = None
    last_transcript: str | None = None
    is_active: bool = True
    started_at: datetime = Field(default_factory=_utc_now)


class DemoObserveResponse(BaseModel):
    """Full response returned after observing a captured PowerPoint screenshot."""

    session: DemoSessionState
    current_step: DemoStep
    observed_state: ObservedState
    verification: VerificationResult
    feedback: TutorFeedback
    audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    tts_latency_ms: float | None = None
    total_latency_ms: float = 0.0
    activities: list[ProviderActivity] = Field(default_factory=list)


class DemoSpeakRequest(BaseModel):
    """Request payload for direct Sarvam Bulbul TTS synthesis."""

    session_id: str = "default"
    text: str = Field(..., min_length=1, max_length=1500)
    language: str = "hi-IN"
    speaker: str | None = None


class DemoSpeakResponse(BaseModel):
    """Audio payload and real latency metadata returned from Bulbul TTS."""

    audio_base64: str
    audio_mime_type: str = "audio/wav"
    model_identifier: str
    speaker: str
    language: str
    latency_ms: float
    request_id: str | None = None


class DemoAskRequest(BaseModel):
    """Request payload when learner submits a text or transcribed question."""

    session_id: str
    question: str = Field(..., min_length=1, max_length=600)
    language: str = "hi-IN"
    synthesize_audio: bool = True


class DemoAskResponse(BaseModel):
    """Response to a learner question with reasoning, optional audio, and activity."""

    question: str
    answer: str
    audio_base64: str | None = None
    audio_mime_type: str = "audio/wav"
    reasoning_model: str
    reasoning_latency_ms: float
    tts_latency_ms: float | None = None
    activities: list[ProviderActivity] = Field(default_factory=list)


class DemoTranscribeResponse(BaseModel):
    """Speech-to-text transcript returned by Sarvam Saaras v4."""

    transcript: str
    language_code: str | None = None
    language_probability: float | None = None
    latency_ms: float
    model_identifier: str
    activity: ProviderActivity
