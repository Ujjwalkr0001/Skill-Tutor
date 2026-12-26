"""Enumerations for learner preferences, goals, and skill levels."""

from __future__ import annotations

from enum import StrEnum


class SpeakingPace(StrEnum):
    """Preferred speaking pace for the AI teacher."""

    SLOW = "SLOW"
    NORMAL = "NORMAL"
    FAST = "FAST"


class ExplanationDetail(StrEnum):
    """Preferred depth of explanations."""

    SIMPLE = "SIMPLE"
    STANDARD = "STANDARD"
    DETAILED = "DETAILED"


class LearningModality(StrEnum):
    """Preferred learning interaction modality."""

    TEXT = "TEXT"
    VOICE = "VOICE"
    VISUAL = "VISUAL"
    PRACTICAL = "PRACTICAL"
    MIXED = "MIXED"


class ConnectivityPreference(StrEnum):
    """Network bandwidth preference for media delivery."""

    LOW_BANDWIDTH = "LOW_BANDWIDTH"
    STANDARD = "STANDARD"


class SkillLevel(StrEnum):
    """Self-reported or desired skill proficiency level."""

    UNKNOWN = "UNKNOWN"
    BEGINNER = "BEGINNER"
    INTERMEDIATE = "INTERMEDIATE"
    ADVANCED = "ADVANCED"


class GoalStatus(StrEnum):
    """Lifecycle status of an individual learning goal."""

    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ARCHIVED = "ARCHIVED"
