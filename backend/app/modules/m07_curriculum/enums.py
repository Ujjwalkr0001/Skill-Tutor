"""Typed enumerations for Module 07 curriculum generation and adaptive pacing."""

from __future__ import annotations

from enum import StrEnum


class CompetencyCategory(StrEnum):
    """High-level instructional category of a derived competency."""

    CONCEPTUAL = "CONCEPTUAL"
    PROCEDURAL = "PROCEDURAL"
    PRACTICAL = "PRACTICAL"
    SAFETY = "SAFETY"


class CoverageLevel(StrEnum):
    """Qualitative resource coverage assessment for a competency or goal."""

    SUFFICIENT = "SUFFICIENT"
    PARTIAL = "PARTIAL"
    INSUFFICIENT = "INSUFFICIENT"


class CurriculumStatus(StrEnum):
    """Lifecycle status of a versioned curriculum."""

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    ARCHIVED = "ARCHIVED"


class LessonType(StrEnum):
    """Instructional format of an individual lesson."""

    CONCEPT_EXPLANATION = "CONCEPT_EXPLANATION"
    DEMONSTRATION = "DEMONSTRATION"
    GUIDED_PRACTICE = "GUIDED_PRACTICE"
    INDEPENDENT_PRACTICE = "INDEPENDENT_PRACTICE"
    REVIEW = "REVIEW"


class DifficultyLevel(StrEnum):
    """Relative instructional difficulty level."""

    FOUNDATIONAL = "FOUNDATIONAL"
    BEGINNER = "BEGINNER"
    INTERMEDIATE = "INTERMEDIATE"
    ADVANCED = "ADVANCED"


class AssistanceLevel(StrEnum):
    """Scaffolded teacher assistance level supporting gradual release of responsibility."""

    DEMONSTRATION = "DEMONSTRATION"
    STEP_BY_STEP_GUIDANCE = "STEP_BY_STEP_GUIDANCE"
    HINTS_ONLY = "HINTS_ONLY"
    INDEPENDENT = "INDEPENDENT"


class PaceAction(StrEnum):
    """Adaptive pacing action recommended from learner signals."""

    SLOW_DOWN = "SLOW_DOWN"
    MAINTAIN = "MAINTAIN"
    ACCELERATE = "ACCELERATE"
    REMEDIATE = "REMEDIATE"


class MasteryState(StrEnum):
    """Verified mastery state sourced from personal learner knowledge graph."""

    UNKNOWN = "UNKNOWN"
    NOT_STARTED = "NOT_STARTED"
    IN_PROGRESS = "IN_PROGRESS"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    MASTERED = "MASTERED"


class RevisionReason(StrEnum):
    """Trigger explaining why a curriculum revision was generated."""

    INITIAL_GENERATION = "INITIAL_GENERATION"
    RESOURCE_ADDED = "RESOURCE_ADDED"
    RESOURCE_UPDATED = "RESOURCE_UPDATED"
    RESOURCE_REMOVED = "RESOURCE_REMOVED"
    GRAPH_CHANGED = "GRAPH_CHANGED"
    PREFERENCE_UPDATED = "PREFERENCE_UPDATED"
