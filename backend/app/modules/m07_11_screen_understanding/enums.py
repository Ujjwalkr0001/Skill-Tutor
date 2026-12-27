"""Enumerations for Module 7.11 on-demand screen understanding and routing."""

from __future__ import annotations

from enum import StrEnum


class ReasoningRoute(StrEnum):
    """Execution route selected by the adaptive screen-understanding router."""

    BYPASS_NON_VISUAL = "BYPASS_NON_VISUAL"
    LOCAL_DETERMINISTIC = "LOCAL_DETERMINISTIC"
    TEXT_LLM_CACHED = "TEXT_LLM_CACHED"
    GEMMA_VISION_ON_DEMAND = "GEMMA_VISION_ON_DEMAND"
    UNAVAILABLE_INSUFFICIENT_EVIDENCE = "UNAVAILABLE_INSUFFICIENT_EVIDENCE"


class StepProgressStatus(StrEnum):
    """Procedural state matching status for an individual learning step."""

    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    INCORRECT = "INCORRECT"
    VALID_ALTERNATIVE = "VALID_ALTERNATIVE"
    UNCERTAIN = "UNCERTAIN"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class GemmaRejectionReason(StrEnum):
    """Explicit reason codes when an on-demand Gemma invocation is refused or skipped."""

    NONE = "NONE"
    NON_VISUAL_QUESTION = "NON_VISUAL_QUESTION"
    UTTERANCE_NOT_FINALIZED = "UTTERANCE_NOT_FINALIZED"
    LOCAL_EVIDENCE_SUFFICIENT = "LOCAL_EVIDENCE_SUFFICIENT"
    DUPLICATE_UTTERANCE_ID = "DUPLICATE_UTTERANCE_ID"
    BACKGROUND_INFERENCE_DISABLED = "BACKGROUND_INFERENCE_DISABLED"
    SESSION_BUDGET_EXHAUSTED = "SESSION_BUDGET_EXHAUSTED"
    DAILY_BUDGET_EXHAUSTED = "DAILY_BUDGET_EXHAUSTED"
    NO_FRESH_FRAME = "NO_FRESH_FRAME"
    PERMISSION_REVOKED = "PERMISSION_REVOKED"
    CACHE_HIT = "CACHE_HIT"
