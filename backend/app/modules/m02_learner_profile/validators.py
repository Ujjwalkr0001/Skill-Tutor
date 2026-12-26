"""Deterministic domain validation rules for Module 2 learner profiles."""

from __future__ import annotations

import re

from backend.app.core.exceptions import ConflictError, ValidationError
from backend.app.modules.m02_learner_profile.enums import GoalStatus, SkillLevel
from backend.app.modules.m02_learner_profile.schemas import (
    ConsentUpdateRequest,
    LearnerCreateRequest,
    LearningGoalCreateRequest,
)

# Configurable set of supported BCP-47 language codes aligned with Sarvam-first policy.
SUPPORTED_LANGUAGE_CODES: frozenset[str] = frozenset(
    {
        "en-IN",
        "hi-IN",
        "bn-IN",
        "gu-IN",
        "kn-IN",
        "ml-IN",
        "mr-IN",
        "od-IN",
        "pa-IN",
        "ta-IN",
        "te-IN",
        "as-IN",
        "ur-IN",
    }
)

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BCP47_PATTERN = re.compile(r"^([a-z]{2,3})-([a-z]{2})$", re.IGNORECASE)

_ALLOWED_STATUS_TRANSITIONS: dict[GoalStatus, frozenset[GoalStatus]] = {
    GoalStatus.ACTIVE: frozenset({GoalStatus.PAUSED, GoalStatus.COMPLETED, GoalStatus.ARCHIVED}),
    GoalStatus.PAUSED: frozenset({GoalStatus.ACTIVE, GoalStatus.ARCHIVED}),
    GoalStatus.COMPLETED: frozenset({GoalStatus.ARCHIVED}),
    GoalStatus.ARCHIVED: frozenset(),
}


def normalize_language_code(language_code: str) -> str:
    """
    Input:
        language_code (str):
            Raw BCP-47 language identifier such as 'hi-in' or ' EN-IN '.

    Processing:
        1. Strip surrounding whitespace.
        2. Match against the `ll-CC` / `lll-CC` BCP-47 pattern.
        3. Raise ValidationError if the format is invalid.
        4. Format language subtag as lowercase and region subtag as uppercase.

    Output:
        str:
            Normalized BCP-47 language code (e.g., 'hi-IN').

    Edge Cases Considered:
        - Rejects empty strings, whitespace-only values, or malformed tags like 'hindi'.
    """
    cleaned = language_code.strip()
    match = _BCP47_PATTERN.match(cleaned)
    if not match:
        raise ValidationError(
            message=(
                f"Invalid language code format: '{language_code}'. "
                "Expected BCP-47 (e.g. hi-IN)."
            ),
            details={"language_code": language_code},
        )
    return f"{match.group(1).lower()}-{match.group(2).upper()}"


def validate_language_preferences(
    preferred_language: str,
    secondary_languages: list[str],
    allowed_languages: frozenset[str] = SUPPORTED_LANGUAGE_CODES,
) -> tuple[str, list[str]]:
    """
    Input:
        preferred_language (str):
            Primary language identifier chosen by the learner.
        secondary_languages (list[str]):
            Additional language identifiers the learner understands.
        allowed_languages (frozenset[str]):
            Configurable set of supported language codes.

    Processing:
        1. Normalize `preferred_language` and verify membership in `allowed_languages`.
        2. Normalize each secondary language code and verify membership in `allowed_languages`.
        3. Deduplicate secondary languages while preserving insertion order and excluding
           `preferred_language`.

    Output:
        tuple[str, list[str]]:
            Normalized `(preferred_language, secondary_languages)`.

    Edge Cases Considered:
        - Removes duplicate secondary languages and prevents duplicating primary language.
        - Rejects unsupported language codes cleanly with ValidationError.
    """
    primary = normalize_language_code(preferred_language)
    if primary not in allowed_languages:
        raise ValidationError(
            message=f"Unsupported preferred language: '{primary}'.",
            details={"preferred_language": primary},
        )

    normalized_secondary: list[str] = []
    for raw in secondary_languages:
        code = normalize_language_code(raw)
        if code not in allowed_languages:
            raise ValidationError(
                message=f"Unsupported secondary language: '{code}'.",
                details={"secondary_language": code},
            )
        if code != primary and code not in normalized_secondary:
            normalized_secondary.append(code)

    return primary, normalized_secondary


def validate_learning_availability(daily_minutes: int, learning_days: int) -> tuple[int, int]:
    """
    Input:
        daily_minutes (int):
            Minutes per learning day the learner can commit.
        learning_days (int):
            Number of study days per week.

    Processing:
        1. Validate that `daily_minutes` is between 0 and 1440 (24 hours).
        2. Validate that `learning_days` is between 0 and 7.

    Output:
        tuple[int, int]:
            Validated `(daily_minutes, learning_days)`.

    Edge Cases Considered:
        - Allows zero for temporary breaks while rejecting negative or impossible values.
    """
    if not 0 <= daily_minutes <= 1440:
        raise ValidationError(
            message="Daily available minutes must be between 0 and 1440.",
            details={"daily_available_minutes": str(daily_minutes)},
        )
    if not 0 <= learning_days <= 7:
        raise ValidationError(
            message="Learning days per week must be between 0 and 7.",
            details={"learning_days_per_week": str(learning_days)},
        )
    return daily_minutes, learning_days


def calculate_weekly_learning_time(daily_minutes: int, learning_days: int) -> int:
    """
    Input:
        daily_minutes (int):
            Number of minutes the learner can spend learning on each selected day.
        learning_days (int):
            Number of days per week the learner intends to study.

    Processing:
        1. Validate that `daily_minutes` and `learning_days` are within valid ranges.
        2. Multiply `daily_minutes` by `learning_days`.

    Output:
        int:
            Total number of minutes available for learning during one week.

    Edge Cases Considered:
        - Zero available minutes or zero learning days returns zero.
        - Negative daily minutes or days outside 0..7 raises ValidationError.
    """
    valid_minutes, valid_days = validate_learning_availability(daily_minutes, learning_days)
    return valid_minutes * valid_days


def validate_learner_registration(request: LearnerCreateRequest) -> tuple[str, str, str, list[str]]:
    """
    Input:
        request (LearnerCreateRequest):
            Incoming registration request payload.

    Processing:
        1. Normalize and validate email format.
        2. Strip and validate non-empty display_name.
        3. Validate and normalize preferred and secondary languages.

    Output:
        tuple[str, str, str, list[str]]:
            Validated `(email, display_name, preferred_language, secondary_languages)`.

    Edge Cases Considered:
        - Normalizes email to lowercase so uniqueness checks are case-insensitive.
        - Rejects whitespace-only display names.
    """
    email = request.email.strip().lower()
    if not _EMAIL_PATTERN.match(email):
        raise ValidationError(
            message="A valid email address is required.",
            details={"email": "invalid format"},
        )

    display_name = request.display_name.strip()
    if not display_name:
        raise ValidationError(
            message="Display name cannot be empty or whitespace.",
            details={"display_name": "empty"},
        )

    primary, secondary = validate_language_preferences(
        request.preferred_language, request.secondary_languages
    )
    return email, display_name, primary, secondary


def validate_initial_skill_level(skill_level: SkillLevel) -> SkillLevel:
    """
    Input:
        skill_level (SkillLevel):
            Self-reported or desired skill level enum value.

    Processing:
        1. Confirm the supplied value is a valid SkillLevel member.

    Output:
        SkillLevel:
            Validated SkillLevel enum value.

    Edge Cases Considered:
        - Accepts UNKNOWN explicitly when a learner is unsure of their current level.
    """
    if not isinstance(skill_level, SkillLevel):
        raise ValidationError(
            message="Invalid skill level.",
            details={"skill_level": str(skill_level)},
        )
    return skill_level


def validate_learning_goal(request: LearningGoalCreateRequest) -> tuple[str, str, str, str]:
    """
    Input:
        request (LearningGoalCreateRequest):
            Incoming learning goal creation payload.

    Processing:
        1. Strip whitespace from `skill_name`, `learning_objective`, `goal_description`,
           and `prior_experience_notes`.
        2. Reject empty `skill_name` or `learning_objective`.
        3. Validate `self_reported_skill_level` and `desired_skill_level`.

    Output:
        tuple[str, str, str, str]:
            Cleaned `(skill_name, learning_objective, goal_description, prior_experience_notes)`.

    Edge Cases Considered:
        - Accepts any arbitrary non-empty skill name (no hardcoded skill allowlist).
    """
    skill_name = request.skill_name.strip()
    if not skill_name:
        raise ValidationError(
            message="Skill name cannot be empty or whitespace.",
            details={"skill_name": "empty"},
        )

    objective = request.learning_objective.strip()
    if not objective:
        raise ValidationError(
            message="Learning objective cannot be empty or whitespace.",
            details={"learning_objective": "empty"},
        )

    validate_initial_skill_level(request.self_reported_skill_level)
    validate_initial_skill_level(request.desired_skill_level)

    return (
        skill_name,
        objective,
        request.goal_description.strip(),
        request.prior_experience_notes.strip(),
    )


def validate_goal_status_transition(current_status: GoalStatus, new_status: GoalStatus) -> None:
    """
    Input:
        current_status (GoalStatus):
            Existing persisted status of the learning goal.
        new_status (GoalStatus):
            Requested target status for the learning goal.

    Processing:
        1. Allow no-op transitions where `current_status == new_status`.
        2. Check whether `new_status` is permitted from `current_status`.
        3. Raise ConflictError if the transition is disallowed.

    Output:
        None: Completes silently if valid; raises ConflictError otherwise.

    Edge Cases Considered:
        - ARCHIVED is terminal and cannot transition back to ACTIVE or PAUSED.
        - PAUSED goals can resume to ACTIVE or be ARCHIVED.
    """
    if current_status == new_status:
        return

    allowed = _ALLOWED_STATUS_TRANSITIONS.get(current_status, frozenset())
    if new_status not in allowed:
        raise ConflictError(
            message=(
                f"Cannot transition learning goal from '{current_status.value}' "
                f"to '{new_status.value}'."
            ),
            details={"current_status": current_status.value, "target_status": new_status.value},
        )


def validate_consent_update(request: ConsentUpdateRequest) -> dict[str, bool]:
    """
    Input:
        request (ConsentUpdateRequest):
            Partial update payload for learner consent flags.

    Processing:
        1. Extract only fields explicitly provided (non-None).
        2. Verify each provided value is a strict boolean.

    Output:
        dict[str, bool]:
            Mapping of consent field names to validated boolean values.

    Edge Cases Considered:
        - Allows partial updates without altering omitted consent preferences.
        - Rejects empty update payloads? No, returns an empty dict for idempotent PATCH.
    """
    raw_updates = request.model_dump(exclude_none=True)
    for field_name, value in raw_updates.items():
        if not isinstance(value, bool):
            raise ValidationError(
                message=f"Consent field '{field_name}' must be a boolean.",
                details={field_name: str(value)},
            )
    return raw_updates
