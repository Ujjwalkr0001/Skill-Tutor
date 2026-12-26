"""PostgreSQL-backed job manager supporting leasing, retries, and abandoned job recovery."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m03_resources.enums import JobStatus, JobType
from backend.app.modules.m03_resources.models import ResourceJob


async def claim_pending_acquisition_job(
    session: AsyncSession,
    worker_id: str,
    lease_seconds: int = 300,
) -> ResourceJob | None:
    """
    Input:
        session (AsyncSession):
            Short-lived async database session used exclusively for job claiming.
        worker_id (str):
            Unique identifier of the claiming worker instance.
        lease_seconds (int):
            Lease duration before an abandoned job becomes eligible for recovery.

    Processing:
        1. Select one eligible PENDING `YOUTUBE_ACQUISITION` job whose `next_run_at <= now`
           and `cancel_requested` is False.
        2. Use `with_for_update(skip_locked=True)` on PostgreSQL to prevent duplicate claims.
        3. Transition the job to PROCESSING, increment `attempts`, set `worker_id` and
           `lease_expires_at`, and commit immediately so no transaction stays open during I/O.

    Output:
        ResourceJob | None:
            Claimed ResourceJob or None if no pending jobs are ready.

    Edge Cases Considered:
        - Safe under concurrent workers on PostgreSQL via `SKIP LOCKED`.
        - Leaves `RESOURCE_INGESTION` and `WEBSITE_INGESTION` jobs pending for Module 4.
    """
    now = datetime.now(UTC)
    stmt = (
        select(ResourceJob)
        .where(
            ResourceJob.job_type == JobType.YOUTUBE_ACQUISITION,
            ResourceJob.status == JobStatus.PENDING,
            ResourceJob.cancel_requested.is_(False),
            ResourceJob.next_run_at <= now,
        )
        .order_by(ResourceJob.created_at.asc())
        .limit(1)
    )
    dialect_name = session.bind.dialect.name if session.bind is not None else ""
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        return None

    job.status = JobStatus.PROCESSING
    job.attempts += 1
    job.worker_id = worker_id
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.updated_at = now
    await session.commit()
    await session.refresh(job)
    return job


async def release_job_lease(
    session: AsyncSession,
    job_id: uuid.UUID,
    status: JobStatus,
    error_message: str | None = None,
    retry_delay_seconds: int = 0,
) -> ResourceJob | None:
    """
    Input:
        session (AsyncSession):
            Short-lived async session for finalizing job state.
        job_id (uuid.UUID):
            Identifier of the job being released.
        status (JobStatus):
            Final or rescheduled status (COMPLETED, FAILED, CANCELLED, or PENDING for retry).
        error_message (str | None):
            Optional sanitized error summary.
        retry_delay_seconds (int):
            Delay before next retry when `status == PENDING`.

    Processing:
        1. Fetch the job row by `job_id`.
        2. Clear `worker_id` and `lease_expires_at`.
        3. Update `status`, `error_message`, and `next_run_at` if retrying.
        4. Commit and return the updated job.

    Output:
        ResourceJob | None:
            Updated job entity or None if deleted concurrently.

    Edge Cases Considered:
        - Safe if the resource and job were deleted while acquisition ran.
    """
    stmt = select(ResourceJob).where(ResourceJob.job_id == job_id)
    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        return None

    now = datetime.now(UTC)
    job.status = status
    job.worker_id = None
    job.lease_expires_at = None
    job.error_message = error_message[:500] if error_message else None
    job.updated_at = now
    if status == JobStatus.PENDING and retry_delay_seconds > 0:
        job.next_run_at = now + timedelta(seconds=retry_delay_seconds)

    await session.commit()
    await session.refresh(job)
    return job


async def recover_abandoned_jobs(session: AsyncSession) -> int:
    """
    Input:
        session (AsyncSession):
            Async database session.

    Processing:
        1. Find PROCESSING jobs whose `lease_expires_at` is in the past.
        2. Move retryable jobs back to PENDING; mark exhausted jobs as FAILED.
        3. Mark jobs with `cancel_requested=True` as CANCELLED.
        4. Commit changes and return the number of recovered jobs.

    Output:
        int:
            Number of abandoned jobs recovered.

    Edge Cases Considered:
        - Prevents crashed workers from permanently stranding jobs in PROCESSING.
    """
    now = datetime.now(UTC)
    stmt = select(ResourceJob).where(
        ResourceJob.status == JobStatus.PROCESSING,
        ResourceJob.lease_expires_at.is_not(None),
        ResourceJob.lease_expires_at < now,
    )
    abandoned = list((await session.execute(stmt)).scalars().all())
    for job in abandoned:
        job.worker_id = None
        job.lease_expires_at = None
        job.updated_at = now
        if job.cancel_requested:
            job.status = JobStatus.CANCELLED
        elif job.attempts <= job.max_retries:
            job.status = JobStatus.PENDING
            job.next_run_at = now
        else:
            job.status = JobStatus.FAILED
            job.error_message = "Job exceeded retry limit after worker lease expired."
    await session.commit()
    return len(abandoned)
