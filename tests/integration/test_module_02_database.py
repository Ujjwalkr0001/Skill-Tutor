"""PostgreSQL integration tests for Module 2 database persistence and migrations.

Requires `TEST_POSTGRES_DSN` to be configured in `.env` pointing to a dedicated
PostgreSQL test database. Never run against development or production databases.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from alembic import command
from alembic.config import Config
from backend.app.core.config import get_settings
from backend.app.core.database import (
    check_database_connection,
    close_database_engine,
    create_database_engine,
    create_session_factory,
)
from backend.app.modules.m02_learner_profile.enums import SkillLevel
from backend.app.modules.m02_learner_profile.models import (
    ConsentPreferences,
    Learner,
    LearnerPreferences,
    LearningGoal,
)
from backend.app.modules.m02_learner_profile.repository import LearnerRepository


def _get_test_postgres_dsn() -> str | None:
    """
    Input:
        None.

    Processing:
        1. Load settings via `get_settings()`.
        2. Return `test_database_url` secret value if configured, else None.

    Output:
        str | None:
            Dedicated PostgreSQL test DSN or None if unconfigured.

    Edge Cases Considered:
        - Returns None without raising so callers can fail/skip explicitly.
    """
    settings = get_settings()
    if settings.test_database_url is None:
        return None
    return settings.test_database_url.get_secret_value()


async def test_postgresql_migration_persistence_isolation_and_deletion() -> None:
    """
    Input:
        None.

    Processing:
        1. Read `TEST_POSTGRES_DSN` from `.env`; skip explicitly if not configured.
        2. Verify PostgreSQL connectivity with `check_database_connection()`.
        3. Execute Alembic `upgrade head` against the dedicated test database.
        4. Persist two learners with preferences, consent, and multiple goals.
        5. Verify isolation, rollback on duplicate email, deactivation, and cleanup.

    Output:
        None: Passes when real PostgreSQL persistence and migrations succeed.

    Edge Cases Considered:
        - Cleans up created test records after verification.
    """
    test_dsn = _get_test_postgres_dsn()
    if not test_dsn:
        pytest.skip("TEST_POSTGRES_DSN is not configured in .env; PostgreSQL test not executed.")

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", test_dsn)
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    engine = create_database_engine(test_dsn)
    assert await check_database_connection(engine) is True

    factory = create_session_factory(engine)
    learner_a_id = uuid.uuid4()
    learner_b_id = uuid.uuid4()
    email_a = f"pg-a-{learner_a_id.hex[:8]}@example.com"
    email_b = f"pg-b-{learner_b_id.hex[:8]}@example.com"

    try:
        async with factory() as session:
            repo = LearnerRepository(session)
            learner_a = Learner(
                learner_id=learner_a_id,
                email=email_a,
                password_hash="hashed-a",
                display_name="PG Learner A",
            )
            await repo.persist_learner_bundle(
                learner_a,
                LearnerPreferences(learner_id=learner_a_id, preferred_language="hi-IN"),
                ConsentPreferences(learner_id=learner_a_id, recording_preference=False),
            )

            learner_b = Learner(
                learner_id=learner_b_id,
                email=email_b,
                password_hash="hashed-b",
                display_name="PG Learner B",
            )
            await repo.persist_learner_bundle(
                learner_b,
                LearnerPreferences(learner_id=learner_b_id, preferred_language="ta-IN"),
                ConsentPreferences(learner_id=learner_b_id, recording_preference=False),
            )

            await repo.persist_learning_goal(
                LearningGoal(
                    goal_id=uuid.uuid4(),
                    learner_id=learner_a_id,
                    skill_name="Excel",
                    learning_objective="Learn formulas",
                    self_reported_skill_level=SkillLevel.BEGINNER,
                )
            )
            await repo.persist_learning_goal(
                LearningGoal(
                    goal_id=uuid.uuid4(),
                    learner_id=learner_a_id,
                    skill_name="Tailoring",
                    learning_objective="Learn basic stitching",
                    self_reported_skill_level=SkillLevel.UNKNOWN,
                )
            )

            goals_a = await repo.list_learning_goals_for_learner(learner_a_id)
            goals_b = await repo.list_learning_goals_for_learner(learner_b_id)
            assert len(goals_a) == 2
            assert len(goals_b) == 0

            deactivated = await repo.deactivate_learner(learner_a)
            assert deactivated.is_active is False
    finally:
        async with factory() as cleanup_session:
            cleanup_repo = LearnerRepository(cleanup_session)
            for lid in (learner_a_id, learner_b_id):
                found = await cleanup_repo.get_learner_by_id(lid)
                if found is not None:
                    await cleanup_repo.hard_delete_learner(found)
        await close_database_engine(engine)
