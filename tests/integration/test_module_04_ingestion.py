"""PostgreSQL integration tests for Module 4 on the dedicated Neon test branch."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from alembic import command
from alembic.config import Config
from backend.app.core.config import get_settings
from backend.app.core.database import (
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
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    IngestionStatus,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.models import Resource, ResourceVersion
from backend.app.modules.m03_resources.repository import ResourceRepository
from backend.app.modules.m04_ingestion.enums import EvidenceModality, IngestionOutcomeStatus
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import build_source_artifact
from backend.app.modules.m04_ingestion.repository import IngestionRepository
from backend.app.modules.m04_ingestion.schemas import IngestionResult


async def test_postgresql_module_04_artifacts_and_idempotent_rerun() -> None:
    """
    Input:
        None.

    Processing:
        1. Read `TEST_POSTGRES_DSN`; skip explicitly if unconfigured.
        2. Run Alembic `upgrade head` (`0003_m04_ingestion`) in a worker thread.
        3. Persist learner, goal, resource, version, and Module 4 `SourceArtifact` +
           `IngestionRunRecord`.
        4. Re-persist with a new artifact to verify idempotent replacement per version.
        5. Clean up test learner (cascading all rows).

    Output:
        None: Passes when live Neon PostgreSQL persistence and idempotency succeed.

    Edge Cases Considered:
        - Cleans up test records cleanly even on assertion failure.
    """
    settings = get_settings()
    if settings.test_database_url is None:
        pytest.skip("TEST_POSTGRES_DSN is not configured in .env; PostgreSQL test not executed.")

    test_dsn = settings.test_database_url.get_secret_value()
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", test_dsn)
    await asyncio.to_thread(command.upgrade, alembic_cfg, "head")

    engine = create_database_engine(test_dsn)
    factory = create_session_factory(engine)
    lid, gid, rid, vid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    try:
        async with factory() as session:
            l_repo = LearnerRepository(session)
            await l_repo.persist_learner_bundle(
                Learner(
                    learner_id=lid,
                    email=f"m04-{lid.hex[:8]}@example.com",
                    password_hash="hashed",
                    display_name="M04 PG Tester",
                ),
                LearnerPreferences(learner_id=lid, preferred_language="hi-IN"),
                ConsentPreferences(learner_id=lid),
            )
            await l_repo.persist_learning_goal(
                LearningGoal(
                    goal_id=gid,
                    learner_id=lid,
                    skill_name="PowerPoint",
                    learning_objective="Test ingestion",
                    self_reported_skill_level=SkillLevel.BEGINNER,
                )
            )
            r_repo = ResourceRepository(session)
            await r_repo.persist_new_resource_bundle(
                resource=Resource(
                    resource_id=rid,
                    learner_id=lid,
                    goal_id=gid,
                    title="PG Guide",
                    resource_type=ResourceType.MARKDOWN,
                ),
                version=ResourceVersion(
                    version_id=vid,
                    resource_id=rid,
                    version_number=1,
                    acquisition_status=AcquisitionStatus.NOT_REQUIRED,
                    ingestion_status=IngestionStatus.PENDING,
                    processing_strategy=ProcessingStrategy.TEXT_PROCESSING,
                ),
            )

            ing_repo = IngestionRepository(session)
            art1 = build_source_artifact(
                resource_id=rid,
                resource_version_id=vid,
                learner_id=lid,
                goal_id=gid,
                artifact_type="markdown_step",
                modality=EvidenceModality.TEXT,
                original_text="Open PowerPoint.",
                source_locator="step:1",
                extraction_method="markdown_parser",
                provider_name="builtin_markdown",
            )
            res1 = IngestionResult(
                resource_id=rid,
                resource_version_id=vid,
                processing_status=IngestionOutcomeStatus.COMPLETED,
                artifact_count=1,
            )
            await ing_repo.persist_ingestion_artifacts(vid, [art1], res1)
            stored1 = await ing_repo.list_artifacts_for_resource(rid, vid)
            assert len(stored1) == 1

            art2 = build_source_artifact(
                resource_id=rid,
                resource_version_id=vid,
                learner_id=lid,
                goal_id=gid,
                artifact_type="markdown_step",
                modality=EvidenceModality.TEXT,
                original_text="Open PowerPoint Animations tab.",
                source_locator="step:1",
                extraction_method="markdown_parser",
                provider_name="builtin_markdown",
            )
            await ing_repo.persist_ingestion_artifacts(vid, [art2], res1)
            stored2 = await ing_repo.list_artifacts_for_resource(rid, vid)
            assert len(stored2) == 1
            assert stored2[0].artifact_id == art2.artifact_id
    finally:
        async with factory() as cleanup_session:
            l_repo = LearnerRepository(cleanup_session)
            found = await l_repo.get_learner_by_id(lid)
            if found is not None:
                await l_repo.hard_delete_learner(found)
        await close_database_engine(engine)
