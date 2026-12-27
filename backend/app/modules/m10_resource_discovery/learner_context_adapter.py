"""Adapter extracting safe defaults from existing Module 02 LearnerContext."""

from __future__ import annotations

from typing import Any


def extract_learner_context_snapshot(
    learner_context: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Input:
        learner_context (dict[str, Any] | None):
            Optional serialized Module 02 `LearnerContext` dictionary containing
            preferred language, daily minutes, modalities, and verified mastery IDs.

    Processing:
        1. Safely project only known non-sensitive fields from the learner context.
        2. Keep unknown fields as `None` or empty lists (never invent preferences or mastery).

    Output:
        dict[str, Any]:
            Normalized snapshot with `context_ref`, `teaching_language`,
            `available_minutes_per_day`, `available_observation_modalities`,
            `verified_mastery_ids`, and `accessibility_requirements`.

    Edge Cases Considered:
        - Handles `None` or partial dictionaries without raising `KeyError`.
    """
    if not learner_context:
        return {
            "context_ref": None,
            "teaching_language": None,
            "available_minutes_per_day": None,
            "available_observation_modalities": [],
            "verified_mastery_ids": [],
            "accessibility_requirements": [],
        }
    return {
        "context_ref": str(learner_context.get("learner_id") or "") or None,
        "teaching_language": learner_context.get("preferred_language"),
        "available_minutes_per_day": learner_context.get("daily_minutes"),
        "available_observation_modalities": list(
            learner_context.get("available_modalities") or []
        ),
        "verified_mastery_ids": list(learner_context.get("verified_mastery_ids") or []),
        "accessibility_requirements": list(
            learner_context.get("accessibility_requirements") or []
        ),
    }
