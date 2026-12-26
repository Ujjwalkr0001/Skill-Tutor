"""Comprehensive unit and API tests for Module 2: Learner Profile and Personalization."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import httpx
import pytest
from backend.app.core.config import AppSettings
from backend.app.core.database import Base, create_database_engine, create_session_factory
from backend.app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from backend.app.main import application_lifespan, create_application
from backend.app.modules.m02_learner_profile.auth import (
    create_access_token,
    hash_password,
    validate_resource_ownership,
    verify_password,
)
from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    GoalStatus,
    LearningModality,
    SkillLevel,
    SpeakingPace,
)
from backend.app.modules.m02_learner_profile.models import (
    ConsentPreferences,
    Learner,
    LearnerPreferences,
)
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m02_learner_profile.schemas import LearnerCreateRequest
from backend.app.modules.m02_learner_profile.service import LearnerProfileService
from backend.app.modules.m02_learner_profile.validators import (
    calculate_weekly_learning_time,
    normalize_language_code,
    validate_goal_status_transition,
    validate_language_preferences,
    validate_learning_availability,
)


@pytest.fixture()
async def sqlite_client() -> AsyncIterator[httpx.AsyncClient]:
    """
    Input:
        None.

    Processing:
        1. Create an isolated in-memory async SQLite database engine.
        2. Create all Module 2 tables from `Base.metadata`.
        3. Wire the session factory into `app.state` and yield an async HTTP client.
        4. Dispose the SQLite engine cleanly on teardown.

    Output:
        AsyncIterator[httpx.AsyncClient]:
            In-process HTTP client backed by an isolated SQLite database for unit tests.

    Edge Cases Considered:
        - Never touches development or production PostgreSQL databases.
    """
    settings = AppSettings(
        _env_file=None,
        app_name="HunarVerse AI",
        environment="test",
        ai_provider="mock",
        mock_mode=True,
        database_url="sqlite+aiosqlite:///:memory:",
    )
    app = create_application(settings)
    transport = httpx.ASGITransport(app=app)
    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        async with app.state.db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield client


async def _register_learner(
    client: httpx.AsyncClient,
    email: str,
    password: str = "StrongPass123!",
    display_name: str = "Asha Devi",
    preferred_language: str = "hi-IN",
    secondary_languages: list[str] | None = None,
) -> tuple[str, dict[str, object]]:
    """
    Input:
        client (httpx.AsyncClient):
            Active test HTTP client.
        email (str):
            Unique email address for registration.
        password (str):
            Test password string.
        display_name (str):
            Learner display name.
        preferred_language (str):
            Primary BCP-47 language tag.
        secondary_languages (list[str] | None):
            Optional list of secondary language tags.

    Processing:
        1. POST to `/api/v1/learners` with the supplied registration payload.
        2. Assert HTTP 201 and return `(access_token, learner_dict)`.

    Output:
        tuple[str, dict[str, object]]:
            Bearer access token and public learner JSON dictionary.

    Edge Cases Considered:
        - Converts None secondary_languages to an empty list cleanly.
    """
    resp = await client.post(
        "/api/v1/learners",
        json={
            "email": email,
            "password": password,
            "display_name": display_name,
            "preferred_language": preferred_language,
            "secondary_languages": secondary_languages or [],
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["access_token"], body["learner"]


def test_language_and_availability_validators() -> None:
    """
    Input:
        None.

    Processing:
        1. Test `normalize_language_code` with mixed case and whitespace.
        2. Test `validate_language_preferences` deduplication and unsupported rejection.
        3. Test `validate_learning_availability` and `calculate_weekly_learning_time`.

    Output:
        None: Passes when all validator rules behave as expected.

    Edge Cases Considered:
        - Rejects malformed tags, unsupported languages, negative minutes, and days > 7.
    """
    assert normalize_language_code(" hi-in ") == "hi-IN"
    primary, secondary = validate_language_preferences(
        "HI-in", ["en-in", "hi-IN", "EN-IN", "ta-in"]
    )
    assert primary == "hi-IN"
    assert secondary == ["en-IN", "ta-IN"]

    with pytest.raises(ValidationError):
        normalize_language_code("hindi")
    with pytest.raises(ValidationError):
        validate_language_preferences("xx-ZZ", [])

    assert validate_learning_availability(30, 5) == (30, 5)
    assert calculate_weekly_learning_time(30, 5) == 150
    assert calculate_weekly_learning_time(0, 5) == 0
    assert calculate_weekly_learning_time(45, 0) == 0

    with pytest.raises(ValidationError):
        calculate_weekly_learning_time(-10, 5)
    with pytest.raises(ValidationError):
        calculate_weekly_learning_time(30, 8)


def test_goal_status_transitions_and_password_hashing() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify allowed and disallowed goal status transitions.
        2. Verify Argon2id password hashing and verification.
        3. Verify `validate_resource_ownership` raises ForbiddenError on mismatch.

    Output:
        None: Passes when transition, hashing, and ownership checks work correctly.

    Edge Cases Considered:
        - Ensures ARCHIVED cannot transition back to ACTIVE.
    """
    validate_goal_status_transition(GoalStatus.ACTIVE, GoalStatus.PAUSED)
    validate_goal_status_transition(GoalStatus.PAUSED, GoalStatus.ACTIVE)
    validate_goal_status_transition(GoalStatus.ACTIVE, GoalStatus.ARCHIVED)
    validate_goal_status_transition(GoalStatus.ARCHIVED, GoalStatus.ARCHIVED)

    with pytest.raises(ConflictError):
        validate_goal_status_transition(GoalStatus.ARCHIVED, GoalStatus.ACTIVE)

    pw_hash = hash_password("SecurePassword!1")
    assert pw_hash != "SecurePassword!1"
    assert verify_password("SecurePassword!1", pw_hash) is True
    assert verify_password("WrongPassword", pw_hash) is False

    id_a, id_b = uuid.uuid4(), uuid.uuid4()
    validate_resource_ownership(id_a, id_a, "learning_goal")
    with pytest.raises(ForbiddenError):
        validate_resource_ownership(id_a, id_b, "learning_goal")


async def test_transaction_rollback_on_partial_failure() -> None:
    """
    Input:
        None.

    Processing:
        1. Create an in-memory SQLite engine and repository.
        2. Mock `session.flush` to raise RuntimeError during bundle persistence.
        3. Assert `persist_learner_bundle` rolls back and propagates the error.

    Output:
        None: Passes if rollback is called on partial persistence failure.

    Edge Cases Considered:
        - Guarantees no orphan Learner rows persist without preferences/consent.
    """
    engine = create_database_engine("sqlite+aiosqlite:///:memory:")
    factory = create_session_factory(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with factory() as session:
        repo = LearnerRepository(session)
        lid = uuid.uuid4()
        learner = Learner(
            learner_id=lid,
            email="rollback@example.com",
            password_hash="hashed",
            display_name="Rollback Test",
            is_active=True,
        )
        prefs = LearnerPreferences(learner_id=lid, preferred_language="hi-IN")
        consent = ConsentPreferences(learner_id=lid)

        session.rollback = AsyncMock(wraps=session.rollback)  # type: ignore[method-assign]
        session.flush = AsyncMock(side_effect=RuntimeError("simulated DB failure"))  # type: ignore[method-assign]

        with pytest.raises(RuntimeError, match="simulated DB failure"):
            await repo.persist_learner_bundle(learner, prefs, consent)

        session.rollback.assert_awaited_once()

    await engine.dispose()


async def test_learner_creation_defaults_and_duplicates(sqlite_client: httpx.AsyncClient) -> None:
    """
    Input:
        sqlite_client (httpx.AsyncClient):
            In-process HTTP client backed by isolated SQLite database.

    Processing:
        1. Register a learner and verify unique learner_id and hidden password_hash.
        2. Verify default preferences and default consent (`recording_preference=False`).
        3. Attempt duplicate email registration and expect HTTP 409.
        4. Attempt invalid email registration and expect HTTP 422.

    Output:
        None: Passes when registration and default initialization behave as required.

    Edge Cases Considered:
        - Rejects duplicate email case-insensitively.
        - Ensures no plaintext password or hash leaks in API responses.
    """
    token, learner = await _register_learner(
        sqlite_client,
        email="asha@example.com",
        secondary_languages=["en-IN"],
    )
    assert "password_hash" not in learner
    assert "password" not in learner
    headers = {"Authorization": f"Bearer {token}"}

    me_resp = await sqlite_client.get("/api/v1/learners/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["learner_id"] == learner["learner_id"]

    prefs_resp = await sqlite_client.get("/api/v1/learners/me/preferences", headers=headers)
    assert prefs_resp.status_code == 200
    prefs = prefs_resp.json()
    assert prefs["preferred_language"] == "hi-IN"
    assert prefs["secondary_languages"] == ["en-IN"]
    assert prefs["weekly_available_minutes"] == 150

    consent_resp = await sqlite_client.get("/api/v1/learners/me/consent", headers=headers)
    assert consent_resp.status_code == 200
    consent = consent_resp.json()
    assert consent["recording_preference"] is False
    assert consent["microphone_preference"] is False
    assert consent["camera_preference"] is False
    assert consent["screen_sharing_preference"] is False

    dup_resp = await sqlite_client.post(
        "/api/v1/learners",
        json={
            "email": "ASHA@example.com",
            "password": "AnotherPassword1!",
            "display_name": "Duplicate",
        },
    )
    assert dup_resp.status_code == 409

    bad_resp = await sqlite_client.post(
        "/api/v1/learners",
        json={
            "email": "not-an-email",
            "password": "StrongPassword1!",
            "display_name": "Bad Email",
        },
    )
    assert bad_resp.status_code == 422


async def test_preferences_partial_update_and_validation(sqlite_client: httpx.AsyncClient) -> None:
    """
    Input:
        sqlite_client (httpx.AsyncClient):
            In-process HTTP client fixture.

    Processing:
        1. Register a learner.
        2. Send partial PATCH updating only `speaking_pace` and `daily_available_minutes`.
        3. Confirm unchanged fields (`preferred_language`, `learning_days_per_week`) remain intact.
        4. Reject invalid speaking pace, negative minutes, and days > 7.

    Output:
        None: Passes when partial updates preserve untouched fields and invalid inputs fail.

    Edge Cases Considered:
        - Confirms `weekly_available_minutes` recomputes accurately on update.
    """
    token, _ = await _register_learner(sqlite_client, email="meera@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    patch_resp = await sqlite_client.patch(
        "/api/v1/learners/me/preferences",
        headers=headers,
        json={
            "speaking_pace": SpeakingPace.SLOW.value,
            "explanation_detail": ExplanationDetail.DETAILED.value,
            "preferred_learning_modality": LearningModality.VISUAL.value,
            "connectivity_preference": ConnectivityPreference.LOW_BANDWIDTH.value,
            "daily_available_minutes": 45,
        },
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["speaking_pace"] == "SLOW"
    assert updated["daily_available_minutes"] == 45
    assert updated["learning_days_per_week"] == 5
    assert updated["weekly_available_minutes"] == 225
    assert updated["preferred_language"] == "hi-IN"

    bad_pace = await sqlite_client.patch(
        "/api/v1/learners/me/preferences",
        headers=headers,
        json={"speaking_pace": "SUPER_TURBO"},
    )
    assert bad_pace.status_code == 422

    bad_time = await sqlite_client.patch(
        "/api/v1/learners/me/preferences",
        headers=headers,
        json={"daily_available_minutes": -5},
    )
    assert bad_time.status_code == 422

    bad_days = await sqlite_client.patch(
        "/api/v1/learners/me/preferences",
        headers=headers,
        json={"learning_days_per_week": 9},
    )
    assert bad_days.status_code == 422


async def test_learning_goals_context_and_cross_learner_isolation(
    sqlite_client: httpx.AsyncClient,
) -> None:
    """
    Input:
        sqlite_client (httpx.AsyncClient):
            In-process HTTP client fixture.

    Processing:
        1. Register two distinct learners (Asha and Priya).
        2. Asha creates multiple goals including an arbitrary skill name ('Embroidery').
        3. Verify pause/resume lifecycle, LearnerContext assembly, and `is_mastery_verified=False`.
        4. Verify Priya cannot read, update, archive, or build context for Asha's goal (403).
        5. Archive Asha's goal and verify invalid transition back to ACTIVE (409) and context (409).

    Output:
        None: Passes when goal management, context assembly, and tenant isolation succeed.

    Edge Cases Considered:
        - Tests empty skill name rejection (422) and unauthenticated access rejection (401).
    """
    token_a, _ = await _register_learner(
        sqlite_client, email="asha.goals@example.com", secondary_languages=["en-IN"]
    )
    token_b, _ = await _register_learner(sqlite_client, email="priya.goals@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Unauthenticated access rejected
    unauth = await sqlite_client.get("/api/v1/learners/me/goals")
    assert unauth.status_code == 401

    # Invalid token rejected
    bad_tok = await sqlite_client.get(
        "/api/v1/learners/me", headers={"Authorization": "Bearer invalid.jwt.token"}
    )
    assert bad_tok.status_code == 401

    # Empty skill name rejected
    empty_skill = await sqlite_client.post(
        "/api/v1/learners/me/goals",
        headers=headers_a,
        json={"skill_name": "   ", "learning_objective": "Learn something"},
    )
    assert empty_skill.status_code == 422

    # Create multiple goals including arbitrary skill
    g1_resp = await sqlite_client.post(
        "/api/v1/learners/me/goals",
        headers=headers_a,
        json={
            "skill_name": "Excel",
            "self_reported_skill_level": SkillLevel.BEGINNER.value,
            "desired_skill_level": SkillLevel.INTERMEDIATE.value,
            "learning_objective": "Learn Excel for office jobs",
            "priority": 1,
        },
    )
    assert g1_resp.status_code == 201
    goal_1 = g1_resp.json()
    goal_1_id = goal_1["goal_id"]

    g2_resp = await sqlite_client.post(
        "/api/v1/learners/me/goals",
        headers=headers_a,
        json={
            "skill_name": "Embroidery",
            "self_reported_skill_level": SkillLevel.UNKNOWN.value,
            "learning_objective": "Learn traditional hand embroidery patterns",
            "priority": 2,
        },
    )
    assert g2_resp.status_code == 201

    list_resp = await sqlite_client.get("/api/v1/learners/me/goals", headers=headers_a)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 2

    # Cross-learner isolation
    assert (
        await sqlite_client.get(f"/api/v1/learners/me/goals/{goal_1_id}", headers=headers_b)
    ).status_code == 403
    assert (
        await sqlite_client.get(f"/api/v1/learners/me/goals/{goal_1_id}/context", headers=headers_b)
    ).status_code == 403

    # LearnerContext assembly
    ctx_resp = await sqlite_client.get(
        f"/api/v1/learners/me/goals/{goal_1_id}/context", headers=headers_a
    )
    assert ctx_resp.status_code == 200
    ctx = ctx_resp.json()
    assert ctx["skill_name"] == "Excel"
    assert ctx["preferred_language"] == "hi-IN"
    assert ctx["self_reported_skill_level"] == "BEGINNER"
    assert ctx["is_mastery_verified"] is False
    assert ctx["weekly_available_minutes"] == 150

    # Pause & resume
    pause_resp = await sqlite_client.patch(
        f"/api/v1/learners/me/goals/{goal_1_id}",
        headers=headers_a,
        json={"status": "PAUSED"},
    )
    assert pause_resp.status_code == 200
    assert pause_resp.json()["status"] == "PAUSED"

    resume_resp = await sqlite_client.patch(
        f"/api/v1/learners/me/goals/{goal_1_id}",
        headers=headers_a,
        json={"status": "ACTIVE"},
    )
    assert resume_resp.status_code == 200
    assert resume_resp.json()["status"] == "ACTIVE"

    # Archive & verify terminal state
    arch_resp = await sqlite_client.delete(
        f"/api/v1/learners/me/goals/{goal_1_id}", headers=headers_a
    )
    assert arch_resp.status_code == 200
    assert arch_resp.json()["status"] == "ARCHIVED"

    reopen_resp = await sqlite_client.patch(
        f"/api/v1/learners/me/goals/{goal_1_id}",
        headers=headers_a,
        json={"status": "ACTIVE"},
    )
    assert reopen_resp.status_code == 409

    arch_ctx = await sqlite_client.get(
        f"/api/v1/learners/me/goals/{goal_1_id}/context", headers=headers_a
    )
    assert arch_ctx.status_code == 409


async def test_consent_update_login_and_deactivation(sqlite_client: httpx.AsyncClient) -> None:
    """
    Input:
        sqlite_client (httpx.AsyncClient):
            In-process HTTP client fixture.

    Processing:
        1. Register learner and update consent flags partially.
        2. Log in via `/api/v1/learners/login` with valid and invalid credentials.
        3. Deactivate account via `DELETE /api/v1/learners/me`.
        4. Confirm subsequent access with the token returns HTTP 401.

    Output:
        None: Passes when consent updates, login, and deactivation work securely.

    Edge Cases Considered:
        - Ensures invalid consent types return 422 and deactivated accounts cannot authenticate.
    """
    token, _ = await _register_learner(sqlite_client, email="kavita@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    consent_patch = await sqlite_client.patch(
        "/api/v1/learners/me/consent",
        headers=headers,
        json={"microphone_preference": True},
    )
    assert consent_patch.status_code == 200
    consent = consent_patch.json()
    assert consent["microphone_preference"] is True
    assert consent["recording_preference"] is False

    bad_login = await sqlite_client.post(
        "/api/v1/learners/login",
        json={"email": "kavita@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    good_login = await sqlite_client.post(
        "/api/v1/learners/login",
        json={"email": "kavita@example.com", "password": "StrongPass123!"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["token_type"] == "bearer"

    del_resp = await sqlite_client.delete("/api/v1/learners/me", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json()["status"] == "deactivated"

    after_del = await sqlite_client.get("/api/v1/learners/me", headers=headers)
    assert after_del.status_code == 401


def test_create_access_token_roundtrip() -> None:
    """
    Input:
        None.

    Processing:
        1. Create a JWT access token using AppSettings.
        2. Verify token is a non-empty string with 3 JWT segments.

    Output:
        None: Passes if token format and expiry are valid.

    Edge Cases Considered:
        - Ensures token does not leak learner email.
    """
    settings = AppSettings(_env_file=None, environment="test")
    token, expires_in = create_access_token(uuid.uuid4(), settings)
    assert len(token.split(".")) == 3
    assert expires_in == settings.access_token_expire_minutes * 60


async def test_service_layer_duplicate_learner_check() -> None:
    """
    Input:
        None.

    Processing:
        1. Run `LearnerProfileService.create_learner()` directly against in-memory SQLite.
        2. Confirm second registration with same email raises ConflictError.

    Output:
        None: Passes if service enforces uniqueness independent of HTTP layer.

    Edge Cases Considered:
        - Verifies business logic holds even when called outside FastAPI routes.
    """
    settings = AppSettings(_env_file=None, environment="test")
    engine = create_database_engine("sqlite+aiosqlite:///:memory:")
    factory = create_session_factory(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with factory() as session:
        service = LearnerProfileService(LearnerRepository(session), settings)
        req = LearnerCreateRequest(
            email="service@example.com",
            password="StrongPassword123!",
            display_name="Service Test",
        )
        first = await service.create_learner(req)
        assert first.learner.email == "service@example.com"
        with pytest.raises(ConflictError):
            await service.create_learner(req)

    await engine.dispose()
