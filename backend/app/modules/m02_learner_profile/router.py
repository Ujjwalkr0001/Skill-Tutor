"""FastAPI router exposing Module 2 learner profile, preference, goal, and consent APIs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m02_learner_profile.auth import (
    authenticate_learner,
    create_access_token,
    get_current_learner,
)
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m02_learner_profile.schemas import (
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
    LoginRequest,
    PreferenceResponse,
    PreferenceUpdateRequest,
    TokenResponse,
)
from backend.app.modules.m02_learner_profile.service import (
    LearnerProfileService,
    build_learner_response,
)

router = APIRouter(prefix="/api/v1/learners", tags=["Learners"])


def _get_service(
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> LearnerProfileService:
    """
    Input:
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Instantiate `LearnerRepository(session)`.
        2. Return `LearnerProfileService(repo, settings)`.

    Output:
        LearnerProfileService:
            Initialized service instance scoped to the current request.

    Edge Cases Considered:
        - Keeps session lifecycle managed by FastAPI's dependency generator.
    """
    return LearnerProfileService(LearnerRepository(session), settings)


@router.post(
    "",
    response_model=LearnerRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new learner",
)
async def register_learner(
    request: LearnerCreateRequest,
    service: LearnerProfileService = Depends(_get_service),
) -> LearnerRegistrationResponse:
    """
    Input:
        request (LearnerCreateRequest):
            Learner registration details including email, password, display name, and languages.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Delegate registration, default preference/consent creation, and token issuance
           to `service.create_learner(request)`.

    Output:
        LearnerRegistrationResponse:
            Created learner profile and initial bearer access token (HTTP 201).

    Edge Cases Considered:
        - Returns 409 Conflict for duplicate emails and 422 for invalid inputs.
    """
    return await service.create_learner(request)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate learner and issue access token",
)
async def login_learner(
    request: LoginRequest,
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> TokenResponse:
    """
    Input:
        request (LoginRequest):
            Learner email and plaintext password.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Application settings for JWT signing.

    Processing:
        1. Authenticate credentials via `authenticate_learner()`.
        2. Mint a JWT bearer token via `create_access_token()`.

    Output:
        TokenResponse:
            Signed bearer access token and expiration duration.

    Edge Cases Considered:
        - Returns generic HTTP 401 on wrong email, wrong password, or inactive account.
    """
    learner = await authenticate_learner(
        LearnerRepository(session), request.email, request.password
    )
    token, expires_in = create_access_token(learner.learner_id, settings)
    return TokenResponse(access_token=token, expires_in_seconds=expires_in)


@router.get("/me", response_model=LearnerResponse, summary="Get authenticated learner profile")
async def get_me(current_learner: Learner = Depends(get_current_learner)) -> LearnerResponse:
    """
    Input:
        current_learner (Learner):
            Authenticated learner resolved from the Bearer token.

    Processing:
        1. Convert the authenticated ORM entity into `LearnerResponse`.

    Output:
        LearnerResponse:
            Public profile of the authenticated learner.

    Edge Cases Considered:
        - Never exposes password hash or allows fetching another learner's profile.
    """
    return build_learner_response(current_learner)


@router.delete("/me", response_model=DeactivationResponse, summary="Deactivate current learner")
async def deactivate_me(
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> DeactivationResponse:
    """
    Input:
        current_learner (Learner):
            Authenticated active learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Deactivate the learner account via `service.deactivate_current_learner()`.

    Output:
        DeactivationResponse:
            Deactivation status and scope note.

    Edge Cases Considered:
        - Subsequent API requests with the same token are rejected with HTTP 401.
    """
    return await service.deactivate_current_learner(current_learner)


@router.get(
    "/me/preferences",
    response_model=PreferenceResponse,
    summary="Get learner preferences",
)
async def get_preferences_endpoint(
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> PreferenceResponse:
    """
    Input:
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Fetch preferences for `current_learner.learner_id`.

    Output:
        PreferenceResponse:
            Stored learner preferences and computed weekly available minutes.

    Edge Cases Considered:
        - Strictly scoped to the authenticated learner.
    """
    return await service.get_learner_preferences(current_learner.learner_id)


@router.patch(
    "/me/preferences",
    response_model=PreferenceResponse,
    summary="Update learner preferences",
)
async def update_preferences_endpoint(
    request: PreferenceUpdateRequest,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> PreferenceResponse:
    """
    Input:
        request (PreferenceUpdateRequest):
            Partial preference update payload.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Delegate validation, partial merge, and persistence to
           `service.update_learner_preferences()`.

    Output:
        PreferenceResponse:
            Updated learner preferences.

    Edge Cases Considered:
        - Preserves unchanged fields when only a subset is supplied.
    """
    return await service.update_learner_preferences(current_learner.learner_id, request)


@router.post(
    "/me/goals",
    response_model=LearningGoalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new learning goal",
)
async def create_goal_endpoint(
    request: LearningGoalCreateRequest,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> LearningGoalResponse:
    """
    Input:
        request (LearningGoalCreateRequest):
            New learning goal details.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Delegate goal validation and persistence to `service.create_learning_goal()`.

    Output:
        LearningGoalResponse:
            Created learning goal (HTTP 201).

    Edge Cases Considered:
        - Accepts arbitrary non-empty skill names.
    """
    return await service.create_learning_goal(current_learner.learner_id, request)


@router.get(
    "/me/goals",
    response_model=list[LearningGoalResponse],
    summary="List all learning goals for the authenticated learner",
)
async def list_goals_endpoint(
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> list[LearningGoalResponse]:
    """
    Input:
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Fetch all learning goals owned by `current_learner.learner_id`.

    Output:
        list[LearningGoalResponse]:
            List of the learner's goals.

    Edge Cases Considered:
        - Returns an empty list if no goals have been created.
    """
    return await service.list_learning_goals(current_learner.learner_id)


@router.get(
    "/me/goals/{goal_id}",
    response_model=LearningGoalResponse,
    summary="Get a specific learning goal",
)
async def get_goal_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> LearningGoalResponse:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Fetch the goal and validate ownership via `service.get_learning_goal()`.

    Output:
        LearningGoalResponse:
            Requested learning goal.

    Edge Cases Considered:
        - Returns 403 Forbidden if the goal belongs to another learner.
    """
    return await service.get_learning_goal(current_learner.learner_id, goal_id)


@router.patch(
    "/me/goals/{goal_id}",
    response_model=LearningGoalResponse,
    summary="Update a learning goal",
)
async def update_goal_endpoint(
    goal_id: uuid.UUID,
    request: LearningGoalUpdateRequest,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> LearningGoalResponse:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        request (LearningGoalUpdateRequest):
            Partial update payload.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Validate ownership, status transitions, and persist changes via
           `service.update_learning_goal()`.

    Output:
        LearningGoalResponse:
            Updated learning goal.

    Edge Cases Considered:
        - Rejects invalid transitions with HTTP 409 Conflict.
    """
    return await service.update_learning_goal(current_learner.learner_id, goal_id, request)


@router.delete(
    "/me/goals/{goal_id}",
    response_model=LearningGoalResponse,
    summary="Archive a learning goal",
)
async def archive_goal_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> LearningGoalResponse:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Archive the goal via `service.archive_learning_goal()`.

    Output:
        LearningGoalResponse:
            Archived learning goal payload.

    Edge Cases Considered:
        - Preserves goal history with status ARCHIVED instead of deleting history silently.
    """
    return await service.archive_learning_goal(current_learner.learner_id, goal_id)


@router.get(
    "/me/goals/{goal_id}/context",
    response_model=LearnerContext,
    summary="Build learner context for downstream AI modules",
)
async def get_goal_context_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> LearnerContext:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Assemble and return `LearnerContext` via `service.build_context()`.

    Output:
        LearnerContext:
            Typed read-model aggregate ready for curriculum, GraphRAG, and teaching modules.

    Edge Cases Considered:
        - Returns 409 if the goal is archived and 403 if owned by another learner.
    """
    return await service.build_context(current_learner.learner_id, goal_id)


@router.get(
    "/me/consent",
    response_model=ConsentResponse,
    summary="Get consent preferences",
)
async def get_consent_endpoint(
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> ConsentResponse:
    """
    Input:
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Fetch consent preferences for `current_learner.learner_id`.

    Output:
        ConsentResponse:
            Stored privacy and media consent preferences.

    Edge Cases Considered:
        - Strictly scoped to the authenticated learner.
    """
    return await service.get_consent_preferences(current_learner.learner_id)


@router.patch(
    "/me/consent",
    response_model=ConsentResponse,
    summary="Update consent preferences",
)
async def update_consent_endpoint(
    request: ConsentUpdateRequest,
    current_learner: Learner = Depends(get_current_learner),
    service: LearnerProfileService = Depends(_get_service),
) -> ConsentResponse:
    """
    Input:
        request (ConsentUpdateRequest):
            Partial consent preference update payload.
        current_learner (Learner):
            Authenticated learner.
        service (LearnerProfileService):
            Injected learner profile service.

    Processing:
        1. Validate and persist updates via `service.update_consent_preferences()`.

    Output:
        ConsentResponse:
            Updated consent preferences.

    Edge Cases Considered:
        - Updating stored consent flags never activates microphone/camera/screen capture.
    """
    return await service.update_consent_preferences(current_learner.learner_id, request)
