"""PostgreSQL integration tests for Module 3 on the dedicated Neon test branch."""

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
    JobStatus,
    JobType,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.job_manager import claim_pending_acquisition_job
from backend.app.modules.m03_resources.manifest_builder import assemble_resource_manifest
from backend.app.modules.m03_resources.models import (
    MediaMetadata,
    Resource,
    ResourceJob,
    ResourceVersion,
)
from backend.app.modules.m03_resources.repository import ResourceRepository


async def test_postgresql_module_03_migrations_jobs_and_manifest() -> None:
    """
    Input:
        None.

    Processing:
        1. Read `TEST_POSTGRES_DSN`; skip explicitly if not configured.
        2. Run Alembic `upgrade head` in a worker thread on the test branch.
        3. Persist a learner, goal, YouTube resource, version, media metadata, and job.
        4. Claim the job using PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED`.
        5. Verify manifest assembly and clean up created test records.

    Output:
        None: Passes when real PostgreSQL persistence and locking succeed.

    Edge Cases Considered:
        - Cleans up test learner (cascading to goals, resources, versions, artifacts, jobs).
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
    learner_id = uuid.uuid4()
    goal_id = uuid.uuid4()
    resource_id = uuid.uuid4()
    version_id = uuid.uuid4()

    try:
        async with factory() as session:
            l_repo = LearnerRepository(session)
            await l_repo.persist_learner_bundle(
                Learner(
                    learner_id=learner_id,
                    email=f"m03-{learner_id.hex[:8]}@example.com",
                    password_hash="hashed",
                    display_name="M03 PG Tester",
                ),
                LearnerPreferences(learner_id=learner_id, preferred_language="hi-IN"),
                ConsentPreferences(learner_id=learner_id),
            )
            await l_repo.persist_learning_goal(
                LearningGoal(
                    goal_id=goal_id,
                    learner_id=learner_id,
                    skill_name="Excel",
                    learning_objective="Test resources",
                    self_reported_skill_level=SkillLevel.BEGINNER,
                )
            )

            r_repo = ResourceRepository(session)
            resource = Resource(
                resource_id=resource_id,
                learner_id=learner_id,
                goal_id=goal_id,
                title="PG YouTube Test",
                resource_type=ResourceType.YOUTUBE,
                original_url="https://www.youtube.com/watch?v=pgTest12345",
                normalized_url="https://www.youtube.com/watch?v=pgTest12345",
                external_video_id="pgTest12345",
            )
            version = ResourceVersion(
                version_id=version_id,
                resource_id=resource_id,
                version_number=1,
                acquisition_status=AcquisitionStatus.PENDING,
                ingestion_status=IngestionStatus.WAITING_FOR_ACQUISITION,
                processing_strategy=ProcessingStrategy.ADAPTIVE_MULTIMODAL,
            )
            meta = MediaMetadata(
                resource_version_id=version_id,
                external_video_id="pgTest12345",
                duration_seconds=480.0,
                metadata_source="mock_metadata",
            )
            job = ResourceJob(
                resource_id=resource_id,
                resource_version_id=version_id,
                learner_id=learner_id,
                job_type=JobType.YOUTUBE_ACQUISITION,
                status=JobStatus.PENDING,
            )
            await r_repo.persist_new_resource_bundle(
                resource=resource,
                version=version,
                media_metadata=meta,
                job=job,
            )

            manifest = assemble_resource_manifest(resource, version, meta, [])
            assert manifest.duration_seconds == 480.0
            assert manifest.resource_type == ResourceType.YOUTUBE

        async with factory() as claim_session:
            claimed = await claim_pending_acquisition_job(claim_session, "pg-worker-1")
            assert claimed is not None
            assert claimed.job_id == job.job_id
            assert claimed.status == JobStatus.PROCESSING
    finally:
        async with factory() as cleanup_session:
            l_repo = LearnerRepository(cleanup_session)
            found = await l_repo.get_learner_by_id(learner_id)
            if found is not None:
                await l_repo.hard_delete_learner(found)
        await close_database_engine(engine)
