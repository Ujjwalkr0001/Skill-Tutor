"""Module 7.10 — Closed-Loop Visual Teaching, Annotation and Action Verification Engine."""

from backend.app.modules.m07_10_visual_teaching.enums import (
    ActionLifecycleStatus,
    AnnotationLifecycleState,
    AnnotationType,
    GroundingOutcome,
    ProgressionDecision,
    TrackingStatus,
    VerificationStatus,
)
from backend.app.modules.m07_10_visual_teaching.service import VisualTeachingService

__all__ = [
    "ActionLifecycleStatus",
    "AnnotationLifecycleState",
    "AnnotationType",
    "GroundingOutcome",
    "ProgressionDecision",
    "TrackingStatus",
    "VerificationStatus",
    "VisualTeachingService",
]
