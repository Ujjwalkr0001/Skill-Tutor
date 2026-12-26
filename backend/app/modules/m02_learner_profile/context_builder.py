"""Learner context builder assembling a read-model aggregate for future AI modules."""

from __future__ import annotations

import uuid

from backend.app.core.exceptions import ConflictError, ResourceNotFoundError
from backend.app.modules.m02_learner_profile.auth import validate_resource_ownership
from backend.app.modules.m02_learner_profile.enums import GoalStatus
from backend.app.modules.m02_learner_profile.models import (
    Learner,
    LearnerPreferences,
    LearningGoal,
)
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m02_learner_profile.schemas import (
    AccessibilityPreferences,
    LearnerContext,
)
from backend.app.modules.m02_learner_profile.validators import calculate_weekly_learning_time


async def load_learner_profile(
    repo: LearnerRepository,
    learner_id: uuid.UUID,
) -> tuple[Learner, LearnerPreferences]:
    """
    Input:
        repo (LearnerRepository):
            Repository instance for database lookups.
        learner_id (uuid.UUID):
            Identifier of the learner whose profile should be loaded.

    Processing:
        1. Load the Learner entity and verify it exists and is active.
        2. Load the associated LearnerPreferences entity.
        3. Raise ResourceNotFoundError if either record is missing or inactive.

    Output:
        tuple[Learner, LearnerPreferences]:
            The active learner identity and stored preferences.

    Edge Cases Considered:
        - Rejects deactivated or missing learner accounts cleanly.
    """
    learner = await repo.get_learner_by_id(learner_id)
    if learner is None or not learner.is_active:
        raise ResourceNotFoundError(
            message="Learner profile not found or inactive.",
            details={"learner_id": str(learner_id)},
        )

    preferences = await repo.get_preferences(learner_id)
    if preferences is None:
        raise ResourceNotFoundError(
            message="Learner preferences not found.",
            details={"learner_id": str(learner_id)},
        )

    return learner, preferences


async def load_active_learning_goal(
    repo: LearnerRepository,
    goal_id: uuid.UUID,
    learner_id: uuid.UUID,
) -> LearningGoal:
    """
    Input:
        repo (LearnerRepository):
            Repository instance for database lookups.
        goal_id (uuid.UUID):
            Identifier of the requested learning goal.
        learner_id (uuid.UUID):
            Authenticated learner ID used for ownership validation.

    Processing:
        1. Fetch the LearningGoal by `goal_id`.
        2. Raise ResourceNotFoundError if the goal does not exist.
        3. Verify ownership via `validate_resource_ownership()`.
        4. Reject ARCHIVED goals with ConflictError.

    Output:
        LearningGoal:
            Validated, owned, non-archived LearningGoal entity.

    Edge Cases Considered:
        - Prevents building active teaching context from another learner's goal (403)
          or from an archived goal (409).
    """
    goal = await repo.get_learning_goal_by_id(goal_id)
    if goal is None:
        raise ResourceNotFoundError(
            message="Learning goal not found.",
            details={"goal_id": str(goal_id)},
        )

    validate_resource_ownership(goal.learner_id, learner_id, resource_type="learning_goal")

    if goal.status == GoalStatus.ARCHIVED:
        raise ConflictError(
            message="Cannot build learner context for an archived learning goal.",
            details={"goal_id": str(goal_id), "status": goal.status.value},
        )

    return goal


def assemble_learner_context(
    learner: Learner,
    preferences: LearnerPreferences,
    goal: LearningGoal,
) -> LearnerContext:
    """
    Input:
        learner (Learner):
            Active learner identity entity.
        preferences (LearnerPreferences):
            Stored learner preferences entity.
        goal (LearningGoal):
            Selected owned learning goal entity.

    Processing:
        1. Compute `weekly_available_minutes` via `calculate_weekly_learning_time()`.
        2. Construct `AccessibilityPreferences` from the stored JSON mapping.
        3. Assemble and return a typed `LearnerContext` with `is_mastery_verified=False`.

    Output:
        LearnerContext:
            Structured read model ready for downstream AI modules.

    Edge Cases Considered:
        - Explicitly marks `is_mastery_verified=False` so self-reported skill level is
          never mistaken for assessed mastery.
    """
    weekly_minutes = calculate_weekly_learning_time(
        preferences.daily_available_minutes,
        preferences.learning_days_per_week,
    )
    accessibility = AccessibilityPreferences.model_validate(preferences.accessibility_preferences)

    return LearnerContext(
        learner_id=learner.learner_id,
        display_name=learner.display_name,
        goal_id=goal.goal_id,
        skill_name=goal.skill_name,
        learning_objective=goal.learning_objective,
        preferred_language=preferences.preferred_language,
        secondary_languages=list(preferences.secondary_languages),
        self_reported_skill_level=goal.self_reported_skill_level,
        desired_skill_level=goal.desired_skill_level,
        prior_experience_notes=goal.prior_experience_notes,
        is_mastery_verified=False,
        speaking_pace=preferences.speaking_pace,
        explanation_detail=preferences.explanation_detail,
        daily_available_minutes=preferences.daily_available_minutes,
        learning_days_per_week=preferences.learning_days_per_week,
        weekly_available_minutes=weekly_minutes,
        preferred_learning_modality=preferences.preferred_learning_modality,
        accessibility_preferences=accessibility,
        connectivity_preference=preferences.connectivity_preference,
    )


async def get_learner_context(
    repo: LearnerRepository,
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> LearnerContext:
    """
    Input:
        repo (LearnerRepository):
            Repository instance for database lookups.
        learner_id (uuid.UUID):
            Authenticated learner ID.
        goal_id (uuid.UUID):
            Target learning goal ID.

    Processing:
        1. Load learner identity and preferences via `load_learner_profile()`.
        2. Load and authorize the goal via `load_active_learning_goal()`.
        3. Assemble and return `LearnerContext` via `assemble_learner_context()`.

    Output:
        LearnerContext:
            Complete read-model context for downstream curriculum and teaching modules.

    Edge Cases Considered:
        - Propagates 404 (missing), 403 (ownership), and 409 (archived goal) errors clearly.
    """
    learner, preferences = await load_learner_profile(repo, learner_id)
    goal = await load_active_learning_goal(repo, goal_id, learner_id)
    return assemble_learner_context(learner, preferences, goal)
