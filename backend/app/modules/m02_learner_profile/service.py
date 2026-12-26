"""Business logic service layer for Module 2 learner profile management."""

from __future__ import annotations

import uuid

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConflictError, ResourceNotFoundError
from backend.app.modules.m02_learner_profile.auth import (
    create_access_token,
    hash_password,
    validate_resource_ownership,
)
from backend.app.modules.m02_learner_profile.context_builder import get_learner_context
from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    GoalStatus,
    LearningModality,
    SpeakingPace,
)
from backend.app.modules.m02_learner_profile.models import (
    ConsentPreferences,
    Learner,
    LearnerPreferences,
    LearningGoal,
)
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m02_learner_profile.schemas import (
    AccessibilityPreferences,
    ConsentResponse,
    ConsentUpdateRequest,
    DeactivationResponse,
    LearnerContext,
    LearnerCreateRequest,
    LearnerRegistrationResponse,
    LearnerResponse,
    LearningGoalCreateRequest,
    LearningGoalResponse,
    LearningGoalUpdateRequest,
    PreferenceResponse,
    PreferenceUpdateRequest,
)
from backend.app.modules.m02_learner_profile.validators import (
    calculate_weekly_learning_time,
    validate_consent_update,
    validate_goal_status_transition,
    validate_language_preferences,
    validate_learner_registration,
    validate_learning_availability,
    validate_learning_goal,
)


def initialize_default_preferences(
    learner_id: uuid.UUID,
    preferred_language: str,
    secondary_languages: list[str],
) -> LearnerPreferences:
    """
    Input:
        learner_id (uuid.UUID):
            Identifier of the newly created learner.
        preferred_language (str):
            Validated primary BCP-47 language code.
        secondary_languages (list[str]):
            Validated list of secondary BCP-47 language codes.

    Processing:
        1. Instantiate LearnerPreferences with inclusive defaults (NORMAL pace,
           SIMPLE detail, MIXED modality, 30 min/day, 5 days/week).

    Output:
        LearnerPreferences:
            Unsaved default preferences entity ready for transactional persistence.

    Edge Cases Considered:
        - Copies `secondary_languages` list to avoid mutating the caller's list.
    """
    return LearnerPreferences(
        learner_id=learner_id,
        preferred_language=preferred_language,
        secondary_languages=list(secondary_languages),
        speaking_pace=SpeakingPace.NORMAL,
        explanation_detail=ExplanationDetail.SIMPLE,
        preferred_learning_modality=LearningModality.MIXED,
        daily_available_minutes=30,
        learning_days_per_week=5,
        accessibility_preferences=AccessibilityPreferences().model_dump(),
        connectivity_preference=ConnectivityPreference.STANDARD,
    )


def initialize_consent_preferences(learner_id: uuid.UUID) -> ConsentPreferences:
    """
    Input:
        learner_id (uuid.UUID):
            Identifier of the newly created learner.

    Processing:
        1. Instantiate ConsentPreferences with all media capture flags and
           `recording_preference` explicitly set to False.

    Output:
        ConsentPreferences:
            Unsaved default consent preferences entity.

    Edge Cases Considered:
        - Continuous recording is always disabled by default for privacy safety.
    """
    return ConsentPreferences(
        learner_id=learner_id,
        microphone_preference=False,
        camera_preference=False,
        screen_sharing_preference=False,
        recording_preference=False,
    )


def build_learner_response(learner: Learner) -> LearnerResponse:
    """
    Input:
        learner (Learner):
            Persisted Learner ORM entity.

    Processing:
        1. Convert the ORM entity into a public LearnerResponse Pydantic schema
           excluding `password_hash`.

    Output:
        LearnerResponse:
            Safe public learner identity payload.

    Edge Cases Considered:
        - Never exposes password hashes or internal SQLAlchemy attributes.
    """
    return LearnerResponse.model_validate(learner)


def build_preference_response(preferences: LearnerPreferences) -> PreferenceResponse:
    """
    Input:
        preferences (LearnerPreferences):
            Persisted LearnerPreferences ORM entity.

    Processing:
        1. Compute `weekly_available_minutes` from daily minutes and days per week.
        2. Validate stored accessibility JSON into `AccessibilityPreferences`.
        3. Construct and return `PreferenceResponse`.

    Output:
        PreferenceResponse:
            Public learner preferences payload with calculated weekly availability.

    Edge Cases Considered:
        - Safely deserializes empty or partial accessibility JSON using schema defaults.
    """
    weekly = calculate_weekly_learning_time(
        preferences.daily_available_minutes,
        preferences.learning_days_per_week,
    )
    return PreferenceResponse(
        learner_id=preferences.learner_id,
        preferred_language=preferences.preferred_language,
        secondary_languages=list(preferences.secondary_languages),
        speaking_pace=preferences.speaking_pace,
        explanation_detail=preferences.explanation_detail,
        preferred_learning_modality=preferences.preferred_learning_modality,
        daily_available_minutes=preferences.daily_available_minutes,
        learning_days_per_week=preferences.learning_days_per_week,
        weekly_available_minutes=weekly,
        accessibility_preferences=AccessibilityPreferences.model_validate(
            preferences.accessibility_preferences
        ),
        connectivity_preference=preferences.connectivity_preference,
        updated_at=preferences.updated_at,
    )


class LearnerProfileService:
    """Application service coordinating Module 2 learner profile workflows."""

    def __init__(self, repo: LearnerRepository, settings: AppSettings) -> None:
        """
        Input:
            repo (LearnerRepository):
                Repository handling database operations.
            settings (AppSettings):
                Application settings for token generation.

        Processing:
            1. Store repository and settings references on the service instance.

        Output:
            None: Initializes LearnerProfileService.

        Edge Cases Considered:
            - Keeps database access isolated inside `repo`.
        """
        self._repo = repo
        self._settings = settings

    async def create_learner(
        self,
        request: LearnerCreateRequest,
    ) -> LearnerRegistrationResponse:
        """
        Input:
            request (LearnerCreateRequest):
                Incoming learner registration payload.

        Processing:
            1. Validate registration data via `validate_learner_registration()`.
            2. Reject duplicate emails with ConflictError.
            3. Hash password with Argon2id and instantiate Learner, default
               LearnerPreferences, and default ConsentPreferences.
            4. Persist all three records atomically via `repo.persist_learner_bundle()`.
            5. Issue a JWT access token and return `LearnerRegistrationResponse`.

        Output:
            LearnerRegistrationResponse:
                Public learner profile and initial bearer access token.

        Edge Cases Considered:
            - Rolls back all three inserts if any database error occurs.
            - Rejects case-insensitive duplicate emails cleanly with HTTP 409.
        """
        email, display_name, primary_lang, secondary_langs = validate_learner_registration(request)

        existing = await self._repo.get_learner_by_email(email)
        if existing is not None:
            raise ConflictError(
                message="A learner with this email already exists.",
                details={"field": "email"},
            )

        learner_id = uuid.uuid4()
        learner = Learner(
            learner_id=learner_id,
            email=email,
            password_hash=hash_password(request.password),
            display_name=display_name,
            is_active=True,
        )
        preferences = initialize_default_preferences(learner_id, primary_lang, secondary_langs)
        consent = initialize_consent_preferences(learner_id)

        persisted = await self._repo.persist_learner_bundle(learner, preferences, consent)
        token, expires_in = create_access_token(persisted.learner_id, self._settings)

        return LearnerRegistrationResponse(
            learner=build_learner_response(persisted),
            access_token=token,
            expires_in_seconds=expires_in,
        )

    async def get_learner_preferences(self, learner_id: uuid.UUID) -> PreferenceResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.

        Processing:
            1. Fetch stored preferences via `repo.get_preferences(learner_id)`.
            2. Raise ResourceNotFoundError if missing.
            3. Return `build_preference_response(preferences)`.

        Output:
            PreferenceResponse:
                Stored preferences with computed weekly learning time.

        Edge Cases Considered:
            - Fails cleanly with 404 if preferences row is unexpectedly missing.
        """
        preferences = await self._repo.get_preferences(learner_id)
        if preferences is None:
            raise ResourceNotFoundError(
                message="Learner preferences not found.",
                details={"learner_id": str(learner_id)},
            )
        return build_preference_response(preferences)

    async def update_learner_preferences(
        self,
        learner_id: uuid.UUID,
        request: PreferenceUpdateRequest,
    ) -> PreferenceResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            request (PreferenceUpdateRequest):
                Partial preference update payload.

        Processing:
            1. Fetch existing preferences (404 if missing).
            2. Merge and validate language preferences if either language field is provided.
            3. Merge and validate learning availability if either time field is provided.
            4. Update only provided optional fields while preserving unchanged values.
            5. Persist via `repo.persist_preferences()` and return `PreferenceResponse`.

        Output:
            PreferenceResponse:
                Updated learner preferences with recomputed weekly learning time.

        Edge Cases Considered:
            - Preserves all omitted fields during partial PATCH updates.
        """
        preferences = await self._repo.get_preferences(learner_id)
        if preferences is None:
            raise ResourceNotFoundError(
                message="Learner preferences not found.",
                details={"learner_id": str(learner_id)},
            )

        if request.preferred_language is not None or request.secondary_languages is not None:
            new_primary = (
                request.preferred_language
                if request.preferred_language is not None
                else preferences.preferred_language
            )
            new_secondary = (
                request.secondary_languages
                if request.secondary_languages is not None
                else list(preferences.secondary_languages)
            )
            primary, secondary = validate_language_preferences(new_primary, new_secondary)
            preferences.preferred_language = primary
            preferences.secondary_languages = secondary

        if (
            request.daily_available_minutes is not None
            or request.learning_days_per_week is not None
        ):
            new_daily = (
                request.daily_available_minutes
                if request.daily_available_minutes is not None
                else preferences.daily_available_minutes
            )
            new_days = (
                request.learning_days_per_week
                if request.learning_days_per_week is not None
                else preferences.learning_days_per_week
            )
            valid_daily, valid_days = validate_learning_availability(new_daily, new_days)
            preferences.daily_available_minutes = valid_daily
            preferences.learning_days_per_week = valid_days

        if request.speaking_pace is not None:
            preferences.speaking_pace = request.speaking_pace
        if request.explanation_detail is not None:
            preferences.explanation_detail = request.explanation_detail
        if request.preferred_learning_modality is not None:
            preferences.preferred_learning_modality = request.preferred_learning_modality
        if request.accessibility_preferences is not None:
            preferences.accessibility_preferences = request.accessibility_preferences.model_dump()
        if request.connectivity_preference is not None:
            preferences.connectivity_preference = request.connectivity_preference

        updated = await self._repo.persist_preferences(preferences)
        return build_preference_response(updated)

    async def create_learning_goal(
        self,
        learner_id: uuid.UUID,
        request: LearningGoalCreateRequest,
    ) -> LearningGoalResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            request (LearningGoalCreateRequest):
                New skill learning goal payload.

        Processing:
            1. Validate fields via `validate_learning_goal(request)`.
            2. Create a LearningGoal entity with `status=GoalStatus.ACTIVE`.
            3. Persist via `repo.persist_learning_goal()`.
            4. Return `LearningGoalResponse`.

        Output:
            LearningGoalResponse:
                Persisted learning goal payload.

        Edge Cases Considered:
            - Allows multiple independent goals per learner with arbitrary skill names.
        """
        skill_name, objective, description, prior_notes = validate_learning_goal(request)
        goal = LearningGoal(
            goal_id=uuid.uuid4(),
            learner_id=learner_id,
            skill_name=skill_name,
            goal_description=description,
            self_reported_skill_level=request.self_reported_skill_level,
            desired_skill_level=request.desired_skill_level,
            prior_experience_notes=prior_notes,
            learning_objective=objective,
            priority=request.priority,
            status=GoalStatus.ACTIVE,
        )
        persisted = await self._repo.persist_learning_goal(goal)
        return LearningGoalResponse.model_validate(persisted)

    async def list_learning_goals(self, learner_id: uuid.UUID) -> list[LearningGoalResponse]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.

        Processing:
            1. Fetch all goals owned by `learner_id`.
            2. Convert each ORM entity into `LearningGoalResponse`.

        Output:
            list[LearningGoalResponse]:
                All learning goals owned by the learner.

        Edge Cases Considered:
            - Returns an empty list if the learner has no goals.
        """
        goals = await self._repo.list_learning_goals_for_learner(learner_id)
        return [LearningGoalResponse.model_validate(goal) for goal in goals]

    async def get_learning_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> LearningGoalResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Requested learning goal identifier.

        Processing:
            1. Load goal by `goal_id`; raise ResourceNotFoundError if missing.
            2. Verify ownership via `validate_resource_ownership()`.
            3. Return `LearningGoalResponse`.

        Output:
            LearningGoalResponse:
                Authorized learning goal payload.

        Edge Cases Considered:
            - Rejects cross-learner access with ForbiddenError (HTTP 403).
        """
        goal = await self._repo.get_learning_goal_by_id(goal_id)
        if goal is None:
            raise ResourceNotFoundError(
                message="Learning goal not found.",
                details={"goal_id": str(goal_id)},
            )
        validate_resource_ownership(goal.learner_id, learner_id, resource_type="learning_goal")
        return LearningGoalResponse.model_validate(goal)

    async def update_learning_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        request: LearningGoalUpdateRequest,
    ) -> LearningGoalResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier to update.
            request (LearningGoalUpdateRequest):
                Partial update payload.

        Processing:
            1. Fetch goal and validate ownership.
            2. Validate status transition if `request.status` is provided.
            3. Apply only provided non-None fields.
            4. Persist via `repo.persist_learning_goal()` and return `LearningGoalResponse`.

        Output:
            LearningGoalResponse:
                Updated learning goal payload.

        Edge Cases Considered:
            - Prevents invalid status transitions (e.g., ARCHIVED -> ACTIVE) with 409 Conflict.
            - Preserves unchanged fields during partial updates.
        """
        goal = await self._repo.get_learning_goal_by_id(goal_id)
        if goal is None:
            raise ResourceNotFoundError(
                message="Learning goal not found.",
                details={"goal_id": str(goal_id)},
            )
        validate_resource_ownership(goal.learner_id, learner_id, resource_type="learning_goal")

        if request.status is not None:
            validate_goal_status_transition(goal.status, request.status)
            goal.status = request.status

        if request.goal_description is not None:
            goal.goal_description = request.goal_description.strip()
        if request.self_reported_skill_level is not None:
            goal.self_reported_skill_level = request.self_reported_skill_level
        if request.desired_skill_level is not None:
            goal.desired_skill_level = request.desired_skill_level
        if request.prior_experience_notes is not None:
            goal.prior_experience_notes = request.prior_experience_notes.strip()
        if request.learning_objective is not None:
            cleaned_obj = request.learning_objective.strip()
            if cleaned_obj:
                goal.learning_objective = cleaned_obj
        if request.priority is not None:
            goal.priority = request.priority

        updated = await self._repo.persist_learning_goal(goal)
        return LearningGoalResponse.model_validate(updated)

    async def archive_learning_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> LearningGoalResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier to archive.

        Processing:
            1. Load goal and verify ownership.
            2. Validate transition to `GoalStatus.ARCHIVED`.
            3. Set status to ARCHIVED and persist.

        Output:
            LearningGoalResponse:
                Archived learning goal payload.

        Edge Cases Considered:
            - Archiving an already archived goal is idempotent.
        """
        goal = await self._repo.get_learning_goal_by_id(goal_id)
        if goal is None:
            raise ResourceNotFoundError(
                message="Learning goal not found.",
                details={"goal_id": str(goal_id)},
            )
        validate_resource_ownership(goal.learner_id, learner_id, resource_type="learning_goal")
        validate_goal_status_transition(goal.status, GoalStatus.ARCHIVED)
        goal.status = GoalStatus.ARCHIVED
        updated = await self._repo.persist_learning_goal(goal)
        return LearningGoalResponse.model_validate(updated)

    async def get_consent_preferences(self, learner_id: uuid.UUID) -> ConsentResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.

        Processing:
            1. Fetch stored consent preferences via `repo.get_consent(learner_id)`.
            2. Raise ResourceNotFoundError if missing.

        Output:
            ConsentResponse:
                Stored privacy and media consent flags.

        Edge Cases Considered:
            - Fails cleanly with 404 if consent row does not exist.
        """
        consent = await self._repo.get_consent(learner_id)
        if consent is None:
            raise ResourceNotFoundError(
                message="Consent preferences not found.",
                details={"learner_id": str(learner_id)},
            )
        return ConsentResponse.model_validate(consent)

    async def update_consent_preferences(
        self,
        learner_id: uuid.UUID,
        request: ConsentUpdateRequest,
    ) -> ConsentResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            request (ConsentUpdateRequest):
                Partial consent update payload.

        Processing:
            1. Fetch stored consent preferences (404 if missing).
            2. Validate provided fields via `validate_consent_update()`.
            3. Apply validated updates and persist via `repo.persist_consent()`.

        Output:
            ConsentResponse:
                Updated consent preferences payload.

        Edge Cases Considered:
            - Stored preferences do not trigger automatic browser/device media capture.
        """
        consent = await self._repo.get_consent(learner_id)
        if consent is None:
            raise ResourceNotFoundError(
                message="Consent preferences not found.",
                details={"learner_id": str(learner_id)},
            )

        updates = validate_consent_update(request)
        for field_name, value in updates.items():
            setattr(consent, field_name, value)

        updated = await self._repo.persist_consent(consent)
        return ConsentResponse.model_validate(updated)

    async def build_context(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> LearnerContext:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Selected learning goal identifier.

        Processing:
            1. Delegate context assembly to `get_learner_context()`.

        Output:
            LearnerContext:
                Aggregated read model for downstream AI modules.

        Edge Cases Considered:
            - Ensures ownership and non-archived goal validation apply uniformly.
        """
        return await get_learner_context(self._repo, learner_id, goal_id)

    async def deactivate_current_learner(
        self,
        learner: Learner,
    ) -> DeactivationResponse:
        """
        Input:
            learner (Learner):
                Authenticated active learner entity to deactivate.

        Processing:
            1. Mark `learner.is_active = False` via `repo.deactivate_learner()`.
            2. Return a DeactivationResponse describing the scope of Module 2 deactivation.

        Output:
            DeactivationResponse:
                Confirmation payload with learner_id and deactivation status.

        Edge Cases Considered:
            - Does not claim deletion of future unimplemented resources, recordings, or graphs.
        """
        updated = await self._repo.deactivate_learner(learner)
        return DeactivationResponse(
            learner_id=updated.learner_id,
            status="deactivated",
            detail=(
                "Learner account deactivated. Existing Module 2 preferences, consent, and goals "
                "are retained inactive; future modules will subscribe to full deletion events."
            ),
        )
