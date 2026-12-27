"""Typed contracts for Module 7.11 LatestFrame, ScreenState, routing, and Gemma results."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m07_11_screen_understanding.enums import (
    GemmaRejectionReason,
    ReasoningRoute,
    StepProgressStatus,
)


class LatestFrame(BaseModel):
    """Single latest authorized screen/camera frame stored in memory (no Base64 at capture)."""

    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = Field(default_factory=lambda: f"frm_{uuid.uuid4().hex[:10]}")
    captured_at: float = Field(default_factory=time.time)
    image_bytes: bytes
    width: int = 0
    height: int = 0
    content_hash: str = ""
    mime_type: str = "image/jpeg"


class UIControl(BaseModel):
    """Read-only accessibility control exposed by Windows UI Automation (optional)."""

    name: str
    control_type: str = ""
    is_selected: bool | None = None
    is_enabled: bool = True
    bbox: tuple[int, int, int, int] | None = None


class ScreenState(BaseModel):
    """Unified evidence-backed screen state combining UIA, cached OCR, and Gemma insights."""

    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = ""
    state_version: int = 0

    application_name: str | None = None
    window_title: str | None = None
    window_handle: int | None = None

    active_tab: str | None = None
    focused_element: str | None = None
    selected_elements: list[str] = Field(default_factory=list)
    visible_controls: list[UIControl] = Field(default_factory=list)
    disabled_controls: list[str] = Field(default_factory=list)

    visible_text: list[str] = Field(default_factory=list)
    visual_observations: list[str] = Field(default_factory=list)
    detected_errors: list[str] = Field(default_factory=list)

    observation_sources: list[str] = Field(default_factory=list)
    field_evidence: dict[str, str] = Field(default_factory=dict)
    field_freshness: dict[str, float] = Field(default_factory=dict)

    captured_at: float = Field(default_factory=time.time)
    processed_at: float = Field(default_factory=time.time)
    limitations: list[str] = Field(default_factory=list)


class GemmaVisualResult(BaseModel):
    """Validated structured response parsed from a single on-demand Gemma 4 vision call."""

    app: str | None = None
    active_tab: str | None = None
    selected_elements: list[str] = Field(default_factory=list)
    visible_controls: list[str] = Field(default_factory=list)
    observed_changes: str = ""
    detected_mistakes: list[str] = Field(default_factory=list)
    expected_postcondition_satisfied: bool | None = None
    spoken_instruction: str = ""
    target_label: str | None = None
    target_bbox_norm: list[float] | None = None
    uncertainty_notes: list[str] = Field(default_factory=list)

    provider_name: str = "Sarvam Token Factory"
    model_identifier: str = "gemma4"
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    raw_content: str = ""


class VisualObservationCacheEntry(BaseModel):
    """Cached validated Gemma observation scoped by session, source, frame hash, and step."""

    session_id: str
    source_id: str
    source_generation: int
    frame_id: str
    frame_hash: str
    screen_state_version: int
    visual_result: GemmaVisualResult
    question_context: str = ""
    learning_step_id: str = ""
    created_at: float = Field(default_factory=time.time)


class ScreenUnderstandingPlan(BaseModel):
    """Routing decision explaining which route executes and whether Gemma is allowed."""

    route: ReasoningRoute
    gemma_allowed: bool = False
    rejection_reason: GemmaRejectionReason = GemmaRejectionReason.NONE
    reason_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ProceduralStepSpec(BaseModel):
    """Minimal step specification evaluated by the deterministic fast-path matcher."""

    step_id: str
    instruction_text: str
    target_description: str = ""
    postconditions: dict[str, Any] = Field(default_factory=dict)
    valid_alternatives: list[dict[str, Any]] = Field(default_factory=list)


class ProceduralMatchResult(BaseModel):
    """Outcome of matching actual ScreenState against expected task steps locally."""

    status: StepProgressStatus
    active_step_id: str = ""
    next_instruction: str = ""
    target: str = ""
    matched_postconditions: list[str] = Field(default_factory=list)
    unmet_postconditions: list[str] = Field(default_factory=list)
    evidence_sufficient: bool = False


class EndOfUtteranceRequest(BaseModel):
    """Finalized learner utterance eligible for adaptive screen-understanding routing."""

    session_id: str
    utterance_id: str
    transcript: str
    is_finalized: bool = True
    language: str = "hi-IN"
    learning_objective: str = ""
    expected_action: str = ""
    expected_postconditions: dict[str, Any] = Field(default_factory=dict)
    steps: list[ProceduralStepSpec] = Field(default_factory=list)
    permission_active: bool = True


class UsageMetrics(BaseModel):
    """Transparent per-service counters for verifying zero-waste Gemma credit policy."""

    total_frames_captured: int = 0
    total_screen_changes: int = 0
    total_completed_utterances: int = 0
    visual_questions_count: int = 0
    gemma_requests_dispatched: int = 0
    gemma_requests_skipped: int = 0
    gemma_cache_hits: int = 0
    gemma_duplicate_requests_prevented: int = 0
    gemma_budget_rejections: int = 0
    gemma_input_tokens: int = 0
    gemma_output_tokens: int = 0
    gemma_last_latency_ms: float = 0.0
