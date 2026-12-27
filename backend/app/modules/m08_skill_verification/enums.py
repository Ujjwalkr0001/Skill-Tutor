"""Enumerations for Module 08 Adaptive Multimodal Skill Verification Engine (AMVE)."""

from __future__ import annotations

from enum import StrEnum


class VerificationCategory(StrEnum):
    """Extensible categories selectable by the dynamic verification strategy planner."""

    PROCEDURAL = "PROCEDURAL"
    SEMANTIC = "SEMANTIC"
    GEOMETRIC = "GEOMETRIC"
    SPATIAL = "SPATIAL"
    TEMPORAL = "TEMPORAL"
    FUNCTIONAL = "FUNCTIONAL"
    VISUAL = "VISUAL"
    STRUCTURAL = "STRUCTURAL"
    MATHEMATICAL = "MATHEMATICAL"
    ACOUSTIC = "ACOUSTIC"
    LOGICAL = "LOGICAL"
    HYBRID = "HYBRID"


class CriterionValidationStatus(StrEnum):
    """Provenance and empirical validation status of a threshold or loss criterion."""

    SOURCE_STATED = "SOURCE_STATED"
    EXTERNALLY_VALIDATED = "EXTERNALLY_VALIDATED"
    EMPIRICALLY_CALIBRATED = "EMPIRICALLY_CALIBRATED"
    PROVISIONAL = "PROVISIONAL"
    REQUIRES_VALIDATION = "REQUIRES_VALIDATION"
    UNSUPPORTED = "UNSUPPORTED"


class SkillVerdict(StrEnum):
    """Final objective-aware verification verdict for an evaluated learner attempt."""

    CORRECT = "CORRECT"
    INCORRECT = "INCORRECT"
    PARTIALLY_CORRECT = "PARTIALLY_CORRECT"
    VALID_ALTERNATIVE = "VALID_ALTERNATIVE"
    IN_PROGRESS = "IN_PROGRESS"
    UNCERTAIN = "UNCERTAIN"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    UNSUPPORTED = "UNSUPPORTED"


class GeometryType(StrEnum):
    """Supported error localization geometry representations."""

    BOUNDING_BOX = "BOUNDING_BOX"
    POINT = "POINT"
    LINE = "LINE"
    POLYLINE = "POLYLINE"
    POLYGON = "POLYGON"
    CONTOUR = "CONTOUR"
    SEGMENTATION_MASK = "SEGMENTATION_MASK"
    LANDMARK_SET = "LANDMARK_SET"
    VECTOR = "VECTOR"
    TEMPORAL_INTERVAL = "TEMPORAL_INTERVAL"


class LocalizationStatus(StrEnum):
    """Whether a detected error could be grounded to actual observed geometry."""

    LOCALIZED = "LOCALIZED"
    UNLOCALIZED = "UNLOCALIZED"
    INSUFFICIENT_VISIBILITY = "INSUFFICIENT_VISIBILITY"
