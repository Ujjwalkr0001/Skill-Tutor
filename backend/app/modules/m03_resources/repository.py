"""Async SQLAlchemy repository for Module 3 resources, versions, artifacts, and jobs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m03_resources.enums import JobStatus, JobType, ResourceType
from backend.app.modules.m03_resources.models import (
    MediaMetadata,
    Resource,
    ResourceArtifact,
    ResourceJob,
    ResourceVersion,
)


class ResourceRepository:
    """Data-access layer encapsulating all Module 3 SQL queries."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.

        Processing:
            1. Store session reference on the repository instance.

        Output:
            None: Initializes ResourceRepository.

        Edge Cases Considered:
            - Callers decide commit boundaries when coordinating storage + DB writes.
        """
        self._session = session

    async def get_resource_by_id(self, resource_id: uuid.UUID) -> Resource | None:
        """
        Input:
            resource_id (uuid.UUID):
                Unique identifier of the resource.

        Processing:
            1. Query `resources` by primary key.

        Output:
            Resource | None:
                Matching Resource entity or None.

        Edge Cases Considered:
            - Caller checks `deleted_at` and ownership explicitly.
        """
        stmt = select(Resource).where(Resource.resource_id == resource_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_resources_for_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> list[Resource]:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.

        Processing:
            1. Select non-deleted resources matching `learner_id` and `goal_id`,
               ordered newest first.

        Output:
            list[Resource]:
                Active resources associated with the goal.

        Edge Cases Considered:
            - Excludes soft-deleted resources (`deleted_at IS NULL`).
        """
        stmt = (
            select(Resource)
            .where(
                Resource.learner_id == learner_id,
                Resource.goal_id == goal_id,
                Resource.deleted_at.is_(None),
            )
            .order_by(Resource.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def find_duplicate_by_hash(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        content_hash: str,
    ) -> tuple[Resource, ResourceVersion] | None:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.
            content_hash (str):
                SHA-256 hex digest of actual file bytes.

        Processing:
            1. Join `resources` and `resource_versions` for non-deleted resources
               matching learner, goal, and content_hash.
            2. Return the first matching `(Resource, ResourceVersion)` tuple or None.

        Output:
            tuple[Resource, ResourceVersion] | None:
                Existing duplicate resource/version pair or None.

        Edge Cases Considered:
            - Strictly scoped to the same learner and goal (no cross-learner deduplication).
        """
        stmt = (
            select(Resource, ResourceVersion)
            .join(ResourceVersion, Resource.resource_id == ResourceVersion.resource_id)
            .where(
                Resource.learner_id == learner_id,
                Resource.goal_id == goal_id,
                Resource.deleted_at.is_(None),
                ResourceVersion.content_hash == content_hash,
            )
            .limit(1)
        )
        row = (await self._session.execute(stmt)).first()
        if row is None:
            return None
        return row[0], row[1]

    async def find_duplicate_youtube_resource(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        external_video_id: str,
    ) -> tuple[Resource, ResourceVersion | None] | None:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.
            external_video_id (str):
                Canonical 11-character YouTube video identifier.

        Processing:
            1. Query non-deleted YOUTUBE resources matching learner, goal, and video ID.
            2. Load its current version if set.

        Output:
            tuple[Resource, ResourceVersion | None] | None:
                Existing duplicate resource and current version, or None.

        Edge Cases Considered:
            - Scoped strictly per learner and learning goal.
        """
        stmt = (
            select(Resource)
            .where(
                Resource.learner_id == learner_id,
                Resource.goal_id == goal_id,
                Resource.resource_type == ResourceType.YOUTUBE,
                Resource.external_video_id == external_video_id,
                Resource.deleted_at.is_(None),
            )
            .limit(1)
        )
        resource = (await self._session.execute(stmt)).scalar_one_or_none()
        if resource is None:
            return None
        version = (
            await self.get_version_by_id(resource.current_version_id)
            if resource.current_version_id
            else None
        )
        return resource, version

    async def get_version_by_id(self, version_id: uuid.UUID) -> ResourceVersion | None:
        """
        Input:
            version_id (uuid.UUID):
                Unique identifier of the resource version.

        Processing:
            1. Query `resource_versions` by primary key.

        Output:
            ResourceVersion | None:
                Matching version entity or None.

        Edge Cases Considered:
            - Returns None cleanly when not found.
        """
        stmt = select(ResourceVersion).where(ResourceVersion.version_id == version_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_versions(self, resource_id: uuid.UUID) -> list[ResourceVersion]:
        """
        Input:
            resource_id (uuid.UUID):
                Parent resource identifier.

        Processing:
            1. Fetch all versions for `resource_id` ordered by version_number descending.

        Output:
            list[ResourceVersion]:
                Ordered version history.

        Edge Cases Considered:
            - Returns an empty list if none exist.
        """
        stmt = (
            select(ResourceVersion)
            .where(ResourceVersion.resource_id == resource_id)
            .order_by(ResourceVersion.version_number.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_media_metadata(self, version_id: uuid.UUID) -> MediaMetadata | None:
        """
        Input:
            version_id (uuid.UUID):
                Resource version identifier.

        Processing:
            1. Query `media_metadata` by `resource_version_id`.

        Output:
            MediaMetadata | None:
                Stored metadata row or None.

        Edge Cases Considered:
            - Returns None for non-media resources like PDFs or text.
        """
        stmt = select(MediaMetadata).where(MediaMetadata.resource_version_id == version_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_artifacts(self, version_id: uuid.UUID) -> list[ResourceArtifact]:
        """
        Input:
            version_id (uuid.UUID):
                Resource version identifier.

        Processing:
            1. Fetch all artifacts linked to `version_id`.

        Output:
            list[ResourceArtifact]:
                List of stored artifact rows.

        Edge Cases Considered:
            - Returns an empty list if no artifacts are registered yet.
        """
        stmt = (
            select(ResourceArtifact)
            .where(ResourceArtifact.resource_version_id == version_id)
            .order_by(ResourceArtifact.created_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def persist_new_resource_bundle(
        self,
        resource: Resource,
        version: ResourceVersion,
        media_metadata: MediaMetadata | None = None,
        artifacts: list[ResourceArtifact] | None = None,
        job: ResourceJob | None = None,
    ) -> Resource:
        """
        Input:
            resource (Resource):
                New Resource entity.
            version (ResourceVersion):
                Initial ResourceVersion entity.
            media_metadata (MediaMetadata | None):
                Optional audio/video technical metadata.
            artifacts (list[ResourceArtifact] | None):
                Optional stored artifact records.
            job (ResourceJob | None):
                Optional acquisition or ingestion background job.

        Processing:
            1. Add resource, version, optional metadata/artifacts, and job to session.
            2. Link `resource.current_version_id = version.version_id`.
            3. Flush, commit atomically, and refresh `resource`.

        Output:
            Resource:
                Persisted Resource entity.

        Edge Cases Considered:
            - Rolls back cleanly on any database failure so caller can run file cleanup.
        """
        try:
            resource.current_version_id = version.version_id
            self._session.add(resource)
            await self._session.flush()
            self._session.add(version)
            await self._session.flush()
            if media_metadata is not None:
                self._session.add(media_metadata)
            for art in artifacts or []:
                self._session.add(art)
            if job is not None:
                self._session.add(job)
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(resource)
            return resource
        except Exception:
            await self._session.rollback()
            raise

    async def create_job(self, job: ResourceJob) -> ResourceJob:
        """
        Input:
            job (ResourceJob):
                New background job entity.

        Processing:
            1. Add, flush, commit, and refresh the job row.

        Output:
            ResourceJob:
                Persisted job entity.

        Edge Cases Considered:
            - Rolls back cleanly on failure.
        """
        try:
            self._session.add(job)
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(job)
            return job
        except Exception:
            await self._session.rollback()
            raise

    async def has_active_job(
        self,
        resource_version_id: uuid.UUID,
        job_type: JobType,
    ) -> bool:
        """
        Input:
            resource_version_id (uuid.UUID):
                Target resource version identifier.
            job_type (JobType):
                Job type to check for duplicates.

        Processing:
            1. Query for any PENDING or PROCESSING job matching version and type.

        Output:
            bool:
                True if an active duplicate job already exists.

        Edge Cases Considered:
            - Prevents queuing duplicate active acquisition or ingestion jobs.
        """
        stmt = (
            select(ResourceJob.job_id)
            .where(
                ResourceJob.resource_version_id == resource_version_id,
                ResourceJob.job_type == job_type,
                ResourceJob.status.in_([JobStatus.PENDING, JobStatus.PROCESSING]),
            )
            .limit(1)
        )
        return (await self._session.execute(stmt)).first() is not None

    async def get_latest_job(
        self,
        resource_id: uuid.UUID,
        job_type: JobType | None = None,
    ) -> ResourceJob | None:
        """
        Input:
            resource_id (uuid.UUID):
                Parent resource identifier.
            job_type (JobType | None):
                Optional job type filter.

        Processing:
            1. Query the newest job for `resource_id`, optionally filtered by `job_type`.

        Output:
            ResourceJob | None:
                Latest matching ResourceJob or None.

        Edge Cases Considered:
            - Returns None cleanly when no jobs exist.
        """
        stmt = select(ResourceJob).where(ResourceJob.resource_id == resource_id)
        if job_type is not None:
            stmt = stmt.where(ResourceJob.job_type == job_type)
        stmt = stmt.order_by(ResourceJob.created_at.desc()).limit(1)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def cancel_resource_jobs(self, resource_id: uuid.UUID) -> int:
        """
        Input:
            resource_id (uuid.UUID):
                Resource whose pending/active jobs should be cancelled.

        Processing:
            1. Select all PENDING or PROCESSING jobs for `resource_id`.
            2. Mark PENDING jobs as CANCELLED immediately.
            3. Set `cancel_requested = True` on PROCESSING jobs for cooperative cancellation.
            4. Commit changes and return the count of affected jobs.

        Output:
            int:
                Number of jobs cancelled or flagged for cooperative cancellation.

        Edge Cases Considered:
            - Distinguishes immediate cancellation (PENDING) from requested cancellation
              (PROCESSING).
        """
        stmt = select(ResourceJob).where(
            ResourceJob.resource_id == resource_id,
            ResourceJob.status.in_([JobStatus.PENDING, JobStatus.PROCESSING]),
        )
        jobs = list((await self._session.execute(stmt)).scalars().all())
        now = datetime.now(UTC)
        for job in jobs:
            job.cancel_requested = True
            job.updated_at = now
            if job.status == JobStatus.PENDING:
                job.status = JobStatus.CANCELLED
                job.lease_expires_at = None
                job.worker_id = None
        await self._session.commit()
        return len(jobs)

    async def soft_delete_resource(self, resource: Resource) -> Resource:
        """
        Input:
            resource (Resource):
                Resource entity to mark deleted.

        Processing:
            1. Set `deleted_at = datetime.now(UTC)`.
            2. Commit and refresh `resource`.

        Output:
            Resource:
                Soft-deleted Resource entity.

        Edge Cases Considered:
            - Idempotent if `deleted_at` is already populated.
        """
        if resource.deleted_at is None:
            resource.deleted_at = datetime.now(UTC)
        await self._session.commit()
        await self._session.refresh(resource)
        return resource
