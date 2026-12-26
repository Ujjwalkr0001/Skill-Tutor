"""Enumerations for Module 4 multimodal ingestion, evidence quality, and candidates."""

from __future__ import annotations

from enum import StrEnum


class EvidenceQualityState(StrEnum):
    """Availability and reliability state of an extracted piece of evidence."""

    AVAILABLE = "AVAILABLE"
    PARTIAL = "PARTIAL"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    UNOBSERVABLE = "UNOBSERVABLE"
    UNSUPPORTED = "UNSUPPORTED"
    FAILED = "FAILED"


class EvidenceModality(StrEnum):
    """Underlying modality of an extracted SourceArtifact."""

    TEXT = "TEXT"
    AUDIO_TRANSCRIPT = "AUDIO_TRANSCRIPT"
    IMAGE = "IMAGE"
    VIDEO_FRAME = "VIDEO_FRAME"
    SCREEN = "SCREEN"
    TABLE = "TABLE"
    CODE = "CODE"
    MATH = "MATH"
    MULTIMODAL = "MULTIMODAL"


class ConfidenceType(StrEnum):
    """Distinguishes deterministic measurements from model-inferred confidence."""

    DETERMINISTIC = "DETERMINISTIC"
    DETECTOR_PROBABILITY = "DETECTOR_PROBABILITY"
    OCR_CONFIDENCE = "OCR_CONFIDENCE"
    MODEL_INFERRED = "MODEL_INFERRED"
    UNAVAILABLE = "UNAVAILABLE"


class FeatureType(StrEnum):
    """Reusable feature categories preserved for future dynamic verification."""

    GEOMETRIC = "GEOMETRIC"
    TEMPORAL = "TEMPORAL"
    PROCEDURAL = "PROCEDURAL"
    DIGITAL_UI = "DIGITAL_UI"
    ACOUSTIC = "ACOUSTIC"
    VISUAL_SEMANTIC = "VISUAL_SEMANTIC"


class VerificationStrategyType(StrEnum):
    """Future verification strategy categories that Module 4 evidence supports."""

    PROCEDURAL = "PROCEDURAL"
    SEMANTIC = "SEMANTIC"
    GEOMETRIC = "GEOMETRIC"
    MATHEMATICAL = "MATHEMATICAL"
    TEMPORAL = "TEMPORAL"
    FUNCTIONAL = "FUNCTIONAL"
    LOGICAL = "LOGICAL"
    ACOUSTIC = "ACOUSTIC"
    VISUAL = "VISUAL"


class CandidateType(StrEnum):
    """Categories of unvalidated candidate knowledge prepared for Module 6."""

    SKILL = "SKILL"
    CONCEPT = "CONCEPT"
    LEARNING_OBJECTIVE = "LEARNING_OBJECTIVE"
    TOOL_OR_MATERIAL = "TOOL_OR_MATERIAL"
    PROCEDURAL_STEP = "PROCEDURAL_STEP"
    PREREQUISITE = "PREREQUISITE"
    EXPECTED_OUTCOME = "EXPECTED_OUTCOME"
    WARNING = "WARNING"
    COMMON_ERROR = "COMMON_ERROR"
    CORRECTION = "CORRECTION"
    ALTERNATIVE_PROCEDURE = "ALTERNATIVE_PROCEDURE"
    PRACTICE_ACTIVITY = "PRACTICE_ACTIVITY"
    LESSON_BOUNDARY = "LESSON_BOUNDARY"


class IngestionOutcomeStatus(StrEnum):
    """Outcome status of running the Module 4 ingestion pipeline."""

    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNSUPPORTED = "UNSUPPORTED"


class CalibrationStatus(StrEnum):
    """Indicates whether coordinates are calibrated to physical units."""

    UNCALIBRATED_PIXELS = "UNCALIBRATED_PIXELS"
    NORMALIZED_IMAGE = "NORMALIZED_IMAGE"
    CALIBRATED_PHYSICAL = "CALIBRATED_PHYSICAL"
    NOT_APPLICABLE = "NOT_APPLICABLE"
