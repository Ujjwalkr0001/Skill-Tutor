"""Enumerations for Module 7.9 adaptive multimodal perception and incremental OCR."""

from __future__ import annotations

from enum import StrEnum


class SourceType(StrEnum):
    """Supported visual input source types across desktop, mobile, and offline media."""

    DESKTOP_SCREEN = "DESKTOP_SCREEN"
    DESKTOP_CAMERA = "DESKTOP_CAMERA"
    MOBILE_SCREEN = "MOBILE_SCREEN"
    MOBILE_CAMERA = "MOBILE_CAMERA"
    RECORDED_VIDEO = "RECORDED_VIDEO"
    UPLOADED_IMAGE = "UPLOADED_IMAGE"


class PerceptionCapability(StrEnum):
    """Reusable skill-independent perception capabilities selectable by the router."""

    TEXT_DETECTION = "TEXT_DETECTION"
    TEXT_RECOGNITION = "TEXT_RECOGNITION"
    OBJECT_DETECTION = "OBJECT_DETECTION"
    OBJECT_TRACKING = "OBJECT_TRACKING"
    LANDMARK_EXTRACTION = "LANDMARK_EXTRACTION"
    MOTION_ANALYSIS = "MOTION_ANALYSIS"
    TEMPORAL_ANALYSIS = "TEMPORAL_ANALYSIS"
    CONTOUR_EXTRACTION = "CONTOUR_EXTRACTION"
    SPATIAL_ANALYSIS = "SPATIAL_ANALYSIS"
    SCREEN_STATE_ANALYSIS = "SCREEN_STATE_ANALYSIS"
    MULTIMODAL_REASONING = "MULTIMODAL_REASONING"


class FreshnessStatus(StrEnum):
    """Freshness classification assigned to cached or aggregated observations."""

    FRESH = "FRESH"
    CACHED_VERIFIED = "CACHED_VERIFIED"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"
    REJECTED_OUTDATED = "REJECTED_OUTDATED"
    CONFLICTING = "CONFLICTING"


class QuestionDependency(StrEnum):
    """Classification of how a learner's spoken question depends on visual evidence."""

    CONTEXT_INDEPENDENT = "CONTEXT_INDEPENDENT"
    USES_FRESH_CACHE = "USES_FRESH_CACHE"
    NEEDS_FRESH_EVIDENCE = "NEEDS_FRESH_EVIDENCE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ExecutionPriority(StrEnum):
    """Scheduling priority for perception plans and asynchronous worker jobs."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT_LEARNER_QUESTION = "URGENT_LEARNER_QUESTION"


class ObservationType(StrEnum):
    """Structured observation families merged by the freshness-aware aggregator."""

    OCR_TEXT = "OCR_TEXT"
    TEXT_PRESENCE = "TEXT_PRESENCE"
    OBJECT_STATE = "OBJECT_STATE"
    MOTION_STATE = "MOTION_STATE"
    SCREEN_STATE = "SCREEN_STATE"
    SEMANTIC_VISION = "SEMANTIC_VISION"
    MOBILE_LOCAL = "MOBILE_LOCAL"
