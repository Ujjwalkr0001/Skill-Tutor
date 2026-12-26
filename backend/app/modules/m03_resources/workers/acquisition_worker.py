"""Standalone PostgreSQL-backed YouTube acquisition worker."""

from __future__ import annotations

import asyncio
import json
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.app.core.config import AppSettings, get_settings
from backend.app.core.database import (
    close_database_engine,
    create_database_engine,
    create_session_factory,
)
from backend.app.core.logging import configure_logging, get_logger
from backend.app.modules.m03_resources.acquisition.acquisition_policy import (
    evaluate_video_acquisition_policy,
)
from backend.app.modules.m03_resources.acquisition.interfaces import (
    MediaAcquisitionProvider,
    MediaAcquisitionRequest,
    MediaAcquisitionResult,
    TranscriptAcquisitionProvider,
    TranscriptAcquisitionRequest,
    TranscriptAcquisitionResult,
    YouTubeMetadataProvider,
)
from backend.app.modules.m03_resources.acquisition.mock_provider import (
    MockMediaAcquisitionProvider,
    MockTranscriptAcquisitionProvider,
    MockYouTubeMetadataProvider,
)
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    ArtifactType,
    IngestionStatus,
    JobStatus,
    JobType,
    ProcessingStrategy,
)
from backend.app.modules.m03_resources.job_manager import (
    claim_pending_acquisition_job,
    recover_abandoned_jobs,
    release_job_lease,
)
from backend.app.modules.m03_resources.media.media_inspector import inspect_media_metadata
from backend.app.modules.m03_resources.media.processing_strategy import (
    select_video_processing_strategy,
)
from backend.app.modules.m03_resources.models import (
    MediaMetadata,
    ResourceArtifact,
    ResourceJob,
)
from backend.app.modules.m03_resources.repository import ResourceRepository
from backend.app.modules.m03_resources.schemas import NormalizedTranscript
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider

logger = get_logger("m03.worker")


def determine_acquisition_status(
    media_ok: bool,
    transcript_ok: bool,
) -> AcquisitionStatus:
    """
    Input:
        media_ok (bool):
            Whether authorized video media was acquired and persisted.
        transcript_ok (bool):
            Whether an authorized transcript was acquired and persisted.

    Processing:
        1. Return COMPLETED when media is acquired (regardless of caption presence).
        2. Return PARTIAL when only transcript was acquired.
        3. Return UNAVAILABLE when neither media nor transcript succeeded.

    Output:
        AcquisitionStatus:
            Final acquisition outcome for the resource version.

    Edge Cases Considered:
        - Preserves transcript when media fails (PARTIAL) and preserves media when
          transcript fails (COMPLETED).
    """
    if media_ok:
        return AcquisitionStatus.COMPLETED
    if transcript_ok:
        return AcquisitionStatus.PARTIAL
    return AcquisitionStatus.UNAVAILABLE


async def _acquire_media_safely(
    media_provider: MediaAcquisitionProvider,
    request: MediaAcquisitionRequest,
    storage: LocalStorageProvider,
) -> MediaAcquisitionResult:
    """
    Input:
        media_provider (MediaAcquisitionProvider):
            Configured media acquisition provider.
        request (MediaAcquisitionRequest):
            Authorized media acquisition request.
        storage (LocalStorageProvider):
            Local storage provider for cleaning partial temporary files on error.

    Processing:
        1. Invoke `media_provider.acquire_video(request)`.
        2. Catch unexpected exceptions, delete temporary file if present, and
           return a sanitized FAILED result.

    Output:
        MediaAcquisitionResult:
            Outcome of video acquisition attempt.

    Edge Cases Considered:
        - Never lets a media failure cancel concurrent transcript acquisition.
    """
    try:
        return await media_provider.acquire_video(request)
    except Exception as exc:
        storage.delete_resource(request.temp_storage_key)
        return MediaAcquisitionResult(
            status=AcquisitionStatus.FAILED,
            acquisition_method="error",
            error_message=f"Media acquisition failed: {exc.__class__.__name__}",
        )


async def _acquire_transcript_safely(
    transcript_provider: TranscriptAcquisitionProvider,
    request: TranscriptAcquisitionRequest,
) -> TranscriptAcquisitionResult:
    """
    Input:
        transcript_provider (TranscriptAcquisitionProvider):
            Configured transcript acquisition provider.
        request (TranscriptAcquisitionRequest):
            Transcript acquisition request.

    Processing:
        1. Invoke `transcript_provider.acquire_transcript(request)`.
        2. Catch unexpected exceptions and return a sanitized FAILED result.

    Output:
        TranscriptAcquisitionResult:
            Outcome of transcript acquisition attempt.

    Edge Cases Considered:
        - Never lets a transcript failure cancel concurrent video acquisition.
    """
    try:
        return await transcript_provider.acquire_transcript(request)
    except Exception as exc:
        return TranscriptAcquisitionResult(
            status=AcquisitionStatus.FAILED,
            acquisition_method="error",
            error_message=f"Transcript acquisition failed: {exc.__class__.__name__}",
        )


async def execute_acquisition_job(
    session_factory: async_sessionmaker[AsyncSession],
    job: ResourceJob,
    storage: LocalStorageProvider,
    settings: AppSettings,
    metadata_provider: YouTubeMetadataProvider,
    media_provider: MediaAcquisitionProvider,
    transcript_provider: TranscriptAcquisitionProvider,
) -> JobStatus:
    """
    Input:
        session_factory (async_sessionmaker[AsyncSession]):
            Factory creating short-lived DB sessions (no transaction held during I/O).
        job (ResourceJob):
            Previously claimed YOUTUBE_ACQUISITION job.
        storage (LocalStorageProvider):
            Local storage provider for artifact persistence and cleanup.
        settings (AppSettings):
            Application settings defining acquisition limits and retries.
        metadata_provider (YouTubeMetadataProvider):
            Provider fetching remote video metadata.
        media_provider (MediaAcquisitionProvider):
            Provider acquiring authorized video media.
        transcript_provider (TranscriptAcquisitionProvider):
            Provider acquiring authorized captions/transcripts.

    Processing:
        1. Open a short DB session to verify the resource is active and read video ID.
        2. Fetch remote metadata outside any DB transaction.
        3. Evaluate acquisition policy (`evaluate_video_acquisition_policy()`).
        4. Acquire eligible media and transcript concurrently outside any DB transaction.
        5. Re-open a short DB session to verify the resource was not deleted/cancelled.
        6. Promote/persist successful artifacts, update version statuses & strategy,
           and create a `RESOURCE_INGESTION` job if usable content exists.
        7. Clean up temp files and finalize job lease state.

    Output:
        JobStatus:
            Final status assigned to the acquisition job.

    Edge Cases Considered:
        - Cleans up temporary media if resource is deleted or cancelled mid-acquisition.
        - Never commits artifacts to soft-deleted resources.
        - Preserves transcript if media fails and preserves media if transcript fails.
    """
    temp_media_key = storage.build_temp_key("acquisition")
    try:
        async with session_factory() as session:
            repo = ResourceRepository(session)
            resource = await repo.get_resource_by_id(job.resource_id)
            version = await repo.get_version_by_id(job.resource_version_id)
            if resource is None or resource.deleted_at is not None or version is None:
                await release_job_lease(
                    session, job.job_id, JobStatus.CANCELLED, "Resource deleted"
                )
                return JobStatus.CANCELLED
            if job.cancel_requested:
                await release_job_lease(session, job.job_id, JobStatus.CANCELLED, "Cancelled")
                return JobStatus.CANCELLED
            external_video_id = resource.external_video_id or ""
            learner_id = resource.learner_id
            goal_id = resource.goal_id
            resource_id = resource.resource_id
            version_id = version.version_id
            version.acquisition_status = AcquisitionStatus.FETCHING_METADATA
            await session.commit()

        metadata = await metadata_provider.fetch_video_metadata(external_video_id)
        decision = evaluate_video_acquisition_policy(
            metadata=metadata,
            settings=settings,
            available_storage_bytes=storage.get_available_bytes(),
        )

        media_res = MediaAcquisitionResult(status=AcquisitionStatus.UNAVAILABLE)
        transcript_res = TranscriptAcquisitionResult(status=AcquisitionStatus.UNAVAILABLE)

        tasks = []
        if decision.acquire_video:
            media_req = MediaAcquisitionRequest(
                resource_version_id=version_id,
                source_url=metadata.source_url,
                is_authorized=metadata.is_authorized_for_download,
                max_duration_seconds=settings.youtube_max_download_duration_seconds,
                max_size_bytes=settings.youtube_max_download_size_mb * 1024 * 1024,
                preferred_max_resolution=settings.youtube_preferred_max_resolution,
                temp_storage_key=temp_media_key,
            )
            tasks.append(_acquire_media_safely(media_provider, media_req, storage))
        if decision.acquire_transcript:
            trans_req = TranscriptAcquisitionRequest(
                resource_id=resource_id,
                resource_version_id=version_id,
                video_id=external_video_id,
                preferred_languages=metadata.available_caption_languages,
            )
            tasks.append(_acquire_transcript_safely(transcript_provider, trans_req))

        if tasks:
            results = await asyncio.gather(*tasks)
            idx = 0
            if decision.acquire_video:
                media_res = results[idx]  # type: ignore[assignment]
                idx += 1
            if decision.acquire_transcript:
                transcript_res = results[idx]  # type: ignore[assignment]

        # Final short DB transaction to persist artifacts & check cancellation/deletion
        async with session_factory() as session:
            repo = ResourceRepository(session)
            resource = await repo.get_resource_by_id(resource_id)
            version = await repo.get_version_by_id(version_id)
            if resource is None or resource.deleted_at is not None or version is None:
                storage.delete_resource(temp_media_key)
                await release_job_lease(
                    session, job.job_id, JobStatus.CANCELLED, "Resource deleted during acquisition"
                )
                return JobStatus.CANCELLED

            limitations = list(decision.known_limitations)
            media_ok = False
            transcript_ok = False
            final_duration = metadata.duration_seconds
            inspected_width = None
            inspected_height = None
            inspected_fps = None
            video_codec = None
            audio_codec = None
            has_audio = None
            has_video = None
            container_format = None
            metadata_source = metadata.metadata_source
            actual_size = None

            if media_res.status == AcquisitionStatus.COMPLETED and media_res.temp_storage_key:
                video_key = storage.build_artifact_key(
                    learner_id, goal_id, resource_id, version_id, "video.mp4"
                )
                promoted_path = storage.promote_temporary_resource(
                    media_res.temp_storage_key, video_key
                )
                try:
                    inspected = inspect_media_metadata(
                        promoted_path, settings.ffprobe_timeout_seconds
                    )
                    if inspected.duration_seconds is not None:
                        final_duration = inspected.duration_seconds
                    inspected_width = inspected.width
                    inspected_height = inspected.height
                    inspected_fps = inspected.fps
                    video_codec = inspected.video_codec
                    audio_codec = inspected.audio_codec
                    has_audio = inspected.has_audio
                    has_video = inspected.has_video
                    container_format = inspected.container_format
                    metadata_source = inspected.metadata_source
                except Exception:
                    limitations.append("FFprobe inspection could not parse acquired media.")

                actual_size = promoted_path.stat().st_size
                from backend.app.modules.m03_resources.hashing import calculate_content_hash

                video_hash = calculate_content_hash(promoted_path)
                session.add(
                    ResourceArtifact(
                        resource_version_id=version_id,
                        artifact_type=ArtifactType.VIDEO_MEDIA,
                        storage_key=video_key,
                        content_hash=video_hash,
                        mime_type=media_res.mime_type or "video/mp4",
                        size_bytes=actual_size,
                        acquisition_method=media_res.acquisition_method,
                        source_reference=metadata.source_url,
                    )
                )
                version.content_hash = video_hash
                version.storage_key = video_key
                version.size_bytes = actual_size
                version.mime_type = media_res.mime_type or "video/mp4"
                media_ok = True
            elif media_res.error_message:
                limitations.append(media_res.error_message)

            if transcript_res.status == AcquisitionStatus.COMPLETED and transcript_res.segments:
                transcript_doc = NormalizedTranscript(
                    resource_id=resource_id,
                    resource_version_id=version_id,
                    language=transcript_res.language,
                    source_type=transcript_res.source_type,
                    segments=transcript_res.segments,
                )
                transcript_bytes = json.dumps(
                    transcript_doc.model_dump(mode="json"), indent=2
                ).encode()
                transcript_key = storage.build_artifact_key(
                    learner_id, goal_id, resource_id, version_id, "transcript.json"
                )
                t_size, t_hash = storage.save_bytes(transcript_key, transcript_bytes)
                session.add(
                    ResourceArtifact(
                        resource_version_id=version_id,
                        artifact_type=ArtifactType.TRANSCRIPT,
                        storage_key=transcript_key,
                        content_hash=t_hash,
                        mime_type="application/json",
                        size_bytes=t_size,
                        language=transcript_res.language,
                        acquisition_method=transcript_res.acquisition_method,
                        source_reference=metadata.source_url,
                    )
                )
                transcript_ok = True
            elif transcript_res.error_message:
                limitations.append(transcript_res.error_message)

            existing_meta = await repo.get_media_metadata(version_id)
            if existing_meta is None:
                session.add(
                    MediaMetadata(
                        resource_version_id=version_id,
                        external_video_id=external_video_id,
                        duration_seconds=final_duration,
                        width=inspected_width,
                        height=inspected_height,
                        fps=inspected_fps,
                        video_codec=video_codec,
                        audio_codec=audio_codec,
                        has_audio=has_audio,
                        has_video=has_video,
                        container_format=container_format,
                        estimated_size_bytes=metadata.estimated_size_bytes,
                        actual_size_bytes=actual_size,
                        source_language=transcript_res.language,
                        available_caption_languages=list(metadata.available_caption_languages),
                        metadata_source=metadata_source,
                    )
                )

            acq_status = determine_acquisition_status(media_ok, transcript_ok)
            strategy: ProcessingStrategy = select_video_processing_strategy(
                duration_seconds=final_duration,
                media_available=media_ok,
                transcript_available=transcript_ok,
                dense_sampling_limit_seconds=settings.video_dense_sampling_max_duration_seconds,
                segmented_threshold_seconds=settings.video_segmented_processing_threshold_seconds,
            )
            version.acquisition_status = acq_status
            version.processing_strategy = strategy
            version.limitations = limitations

            if media_ok or transcript_ok:
                version.ingestion_status = IngestionStatus.PENDING
                if not await repo.has_active_job(version_id, JobType.RESOURCE_INGESTION):
                    session.add(
                        ResourceJob(
                            resource_id=resource_id,
                            resource_version_id=version_id,
                            learner_id=learner_id,
                            job_type=JobType.RESOURCE_INGESTION,
                            status=JobStatus.PENDING,
                            max_retries=settings.acquisition_max_retries,
                        )
                    )
            else:
                version.ingestion_status = IngestionStatus.CANCELLED

            await session.commit()
            await release_job_lease(session, job.job_id, JobStatus.COMPLETED)
            return JobStatus.COMPLETED

    except Exception as exc:
        storage.delete_resource(temp_media_key)
        async with session_factory() as err_session:
            if job.attempts <= job.max_retries:
                await release_job_lease(
                    err_session,
                    job.job_id,
                    JobStatus.PENDING,
                    error_message=f"Retrying after error: {exc.__class__.__name__}",
                    retry_delay_seconds=10,
                )
                return JobStatus.PENDING
            await release_job_lease(
                err_session,
                job.job_id,
                JobStatus.FAILED,
                error_message=f"Acquisition failed: {exc.__class__.__name__}",
            )
            return JobStatus.FAILED


async def run_worker_once(
    settings: AppSettings | None = None,
    poll_interval_seconds: float = 0.0,
) -> int:
    """
    Input:
        settings (AppSettings | None):
            Optional pre-loaded application settings.
        poll_interval_seconds (float):
            Optional wait interval when idle (unused in single-pass execution).

    Processing:
        1. Load settings, configure logging, and initialize database engine & storage.
        2. Recover any abandoned jobs with expired leases.
        3. Claim and execute pending YOUTUBE_ACQUISITION jobs using configured providers.
        4. Close the database engine cleanly.

    Output:
        int:
            Number of acquisition jobs processed in this pass.

    Edge Cases Considered:
        - Uses mock acquisition providers by default because no unauthorized live YouTube
          downloader is configured.
    """
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)
    if resolved.database_url is None:
        raise RuntimeError("POSTGRES_DSN must be configured to run the acquisition worker.")

    engine = create_database_engine(resolved.database_url.get_secret_value())
    factory = create_session_factory(engine)
    storage = LocalStorageProvider(resolved.storage_root_dir)
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"
    processed = 0

    try:
        async with factory() as session:
            await recover_abandoned_jobs(session)

        while True:
            async with factory() as session:
                job = await claim_pending_acquisition_job(
                    session, worker_id, resolved.acquisition_worker_lease_seconds
                )
            if job is None:
                break
            await execute_acquisition_job(
                session_factory=factory,
                job=job,
                storage=storage,
                settings=resolved,
                metadata_provider=MockYouTubeMetadataProvider(),
                media_provider=MockMediaAcquisitionProvider(storage),
                transcript_provider=MockTranscriptAcquisitionProvider(),
            )
            processed += 1
            if poll_interval_seconds < 0:
                break
    finally:
        await close_database_engine(engine)

    logger.info("Acquisition worker pass completed: processed=%s", processed)
    return processed


if __name__ == "__main__":
    asyncio.run(run_worker_once())
