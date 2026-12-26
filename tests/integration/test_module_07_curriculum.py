"""Live Neon PostgreSQL integration test for Module 07 curricula and Alembic 0005."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from backend.app.core.config import get_settings
from backend.app.core.database import (
    close_database_engine,
    create_database_engine,
    create_session_factory,
)
from backend.app.modules.m02_learner_profile.enums import GoalStatus, SkillLevel
from backend.app.modules.m02_learner_profile.models import (
    Learner,
    LearnerPreferences,
    LearningGoal,
)
from backend.app.modules.m07_curriculum.enums import PaceAction, RevisionReason
from backend.app.modules.m07_curriculum.schemas import (
    CurriculumGenerateRequest,
    LearningPaceUpdateRequest,
    LearningPathReviseRequest,
)
from backend.app.modules.m07_curriculum.service import CurriculumService


async def test_module_07_live_postgres_lifecycle() -> None:
    """
    Input:
        None.

    Processing:
        1. Skip cleanly if `TEST_POSTGRES_DSN` is not configured.
        2. Run Alembic `upgrade head` (including `0005_m07_curriculum`) on test branch.
        3. Insert a temporary learner, preferences, and goal.
        4. Generate a curriculum, verify retrieval, revise to v2, update pace state.
        5. Delete the temporary learner (cascading all child rows) and close engine.

    Output:
        None: Asserts live PostgreSQL persistence and versioned curriculum workflow.

    Edge Cases Considered:
        - Uses a separate `try/finally` cleanup so no test records remain on Neon.
    """
    get_settings.cache_clear()
    settings = get_settings()
    if settings.test_database_url is None:
        pytest.skip("TEST_POSTGRES_DSN not configured for live PostgreSQL test.")

    dsn = settings.test_database_url.get_secret_value()
    alembic_cfg = Config(str(Path("alembic.ini").resolve()))
    alembic_cfg.set_main_option("sqlalchemy.url", dsn.replace("%", "%%"))
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    engine = create_database_engine(dsn, echo=False)
    factory = create_session_factory(engine)
    learner_id = uuid.uuid4()
    goal_id = uuid.uuid4()
    try:
        async with factory() as session:
            session.add(
                Learner(
                    learner_id=learner_id,
                    email=f"m07_{uuid.uuid4().hex[:8]}@example.com",
                    password_hash="not-used-in-test",
                    display_name="M07 Test Learner",
                    is_active=True,
                )
            )
            await session.flush()
            session.add(LearnerPreferences(learner_id=learner_id))
            session.add(
                LearningGoal(
                    goal_id=goal_id,
                    learner_id=learner_id,
                    skill_name="Tailoring",
                    goal_description="Learn basic stitching",
                    self_reported_skill_level=SkillLevel.BEGINNER.value,
                    desired_skill_level=SkillLevel.INTERMEDIATE.value,
                    learning_objective="Stitch a straight seam",
                    priority=1,
                    status=GoalStatus.ACTIVE.value,
                )
            )
            await session.commit()

            svc = CurriculumService(session)
            v1 = await svc.generate_curriculum(
                learner_id, goal_id, CurriculumGenerateRequest(graph_version=1)
            )
            assert v1.version == 1

            v2, cs = await svc.revise_learning_path(
                learner_id,
                goal_id,
                LearningPathReviseRequest(
                    reason=RevisionReason.PREFERENCE_UPDATED,
                    new_graph_version=1,
                ),
            )
            assert v2.version == 2
            assert cs.previous_version == 1

            versions = await svc.get_versions(learner_id, v2.curriculum_id)
            assert len(versions) == 2

            decision = await svc.update_learning_pace(
                learner_id,
                goal_id,
                LearningPaceUpdateRequest(mistake_count=3),
            )
            assert decision.action == PaceAction.REMEDIATE
    finally:
        async with factory() as cleanup_session:
            row = await cleanup_session.get(Learner, learner_id)
            if row is not None:
                await cleanup_session.delete(row)
                await cleanup_session.commit()
        await close_database_engine(engine)
