"""Business logic service layer for Module 3 resource management."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConflictError, ResourceNotFoundError
from backend.app.modules.m02_learner_profile.auth import validate_resource_ownership
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m03_resources.enums import (
    AcquisitionStatus,
    ArtifactType,
    IngestionStatus,
    JobStatus,
    JobType,
    ProcessingStrategy,
    ResourceType,
)
from backend.app.modules.m03_resources.file_inspector import (
    detect_file_type,
    get_max_size_bytes,
    sanitize_filename,
)
from backend.app.modules.m03_resources.manifest_builder import assemble_resource_manifest
from backend.app.modules.m03_resources.media.media_inspector import inspect_media_metadata
from backend.app.modules.m03_resources.media.processing_strategy import select_processing_strategy
from backend.app.modules.m03_resources.models import (
    MediaMetadata,
    Resource,
    ResourceArtifact,
    ResourceJob,
    ResourceVersion,
)
from backend.app.modules.m03_resources.repository import ResourceRepository
from backend.app.modules.m03_resources.schemas import (
    ResourceActionResponse,
    ResourceResponse,
    ResourceStatusResponse,
    ResourceVersionResponse,
    URLRegistrationRequest,
    URLRegistrationResponse,
    VideoProcessingInput,
)
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m03_resources.url_utils import parse_resource_url


def _build_resource_response(
    resource: Resource,
    version: ResourceVersion | None,
    duplicate: bool = False,
    job_id: uuid.UUID | None = None,
) -> ResourceResponse:
    """
    Input:
        resource (Resource):
            Persisted Resource entity.
        version (ResourceVersion | None):
            Current ResourceVersion entity if present.
        duplicate (bool):
            True if the request matched an already-registered resource.
        job_id (uuid.UUID | None):
            Optional associated background job identifier.

    Processing:
        1. Assemble public ResourceResponse excluding internal filesystem paths.

    Output:
        ResourceResponse:
            Safe public representation of the resource.

    Edge Cases Considered:
        - Handles resources where current version is None gracefully.
    """
    return ResourceResponse(
        resource_id=resource.resource_id,
        learner_id=resource.learner_id,
        goal_id=resource.goal_id,
        title=resource.title,
        resource_type=resource.resource_type,
        original_filename=resource.original_filename,
        original_url=resource.original_url,
        current_version_id=resource.current_version_id,
        acquisition_status=version.acquisition_status if version else None,
        ingestion_status=version.ingestion_status if version else None,
        processing_strategy=version.processing_strategy if version else None,
        duplicate=duplicate,
        job_id=job_id,
        created_at=resource.created_at,
        updated_at=resource.updated_at,
    )


class ResourceService:
    """Application service coordinating uploads, URLs, versioning, manifests, and deletion."""

    def __init__(
        self,
        session: AsyncSession,
        storage: LocalStorageProvider,
        settings: AppSettings,
    ) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.
            storage (LocalStorageProvider):
                Local storage backend for file/artifact operations.
            settings (AppSettings):
                Application settings for limits and strategy thresholds.

        Processing:
            1. Store session, repositories, storage, and settings references.

        Output:
            None: Initializes ResourceService.

        Edge Cases Considered:
            - Keeps learner goal ownership validation inside the same request session.
        """
        self._session = session
        self._repo = ResourceRepository(session)
        self._learner_repo = LearnerRepository(session)
        self._storage = storage
        self._settings = settings

    async def validate_learning_goal_access(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> None:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Fetch learning goal by `goal_id`; raise ResourceNotFoundError if missing.
            2. Validate ownership via `validate_resource_ownership()`.

        Output:
            None: Completes silently if authorized.

        Edge Cases Considered:
            - Prevents attaching resources to another learner's goal (HTTP 403).
        """
        goal = await self._learner_repo.get_learning_goal_by_id(goal_id)
        if goal is None:
            raise ResourceNotFoundError(
                message="Learning goal not found.",
                details={"goal_id": str(goal_id)},
            )
        validate_resource_ownership(goal.learner_id, learner_id, resource_type="learning_goal")

    async def _require_owned_resource(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> Resource:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            resource_id (uuid.UUID):
                Target resource identifier.

        Processing:
            1. Fetch resource by `resource_id`.
            2. Raise ResourceNotFoundError if missing or soft-deleted.
            3. Enforce ownership via `validate_resource_ownership()`.

        Output:
            Resource:
                Authorized active Resource entity.

        Edge Cases Considered:
            - Returns 404 for soft-deleted resources and 403 for cross-learner access.
        """
        resource = await self._repo.get_resource_by_id(resource_id)
        if resource is None or resource.deleted_at is not None:
            raise ResourceNotFoundError(
                message="Resource not found.",
                details={"resource_id": str(resource_id)},
            )
        validate_resource_ownership(resource.learner_id, learner_id, resource_type="resource")
        return resource

    async def upload_file_resource(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        filename: str,
        chunks: AsyncIterator[bytes],
        title: str | None = None,
    ) -> ResourceResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.
            filename (str):
                Client-declared filename.
            chunks (AsyncIterator[bytes]):
                Async stream of uploaded file bytes.
            title (str | None):
                Optional display title.

        Processing:
            1. Verify goal ownership and sanitize filename.
            2. Stream upload into temporary storage enforcing maximum overall size.
            3. Detect actual file signature/type and verify type-specific size limit.
            4. Check for duplicate SHA-256 content within same learner and goal.
            5. Inspect FFprobe metadata when AUDIO or VIDEO.
            6. Promote temp file to permanent storage and persist Resource, Version,
               Artifact, optional MediaMetadata, and RESOURCE_INGESTION job atomically.
            7. Run compensating file cleanup if database persistence fails.

        Output:
            ResourceResponse:
                Public response indicating whether the resource was newly created or duplicate.

        Edge Cases Considered:
            - Cleans up temporary files on validation failure, duplicate hit, or DB error.
            - Cleans up promoted permanent file if DB commit fails.
        """
        await self.validate_learning_goal_access(learner_id, goal_id)
        safe_name = sanitize_filename(filename)
        temp_key = self._storage.build_temp_key("upload")
        promoted_key: str | None = None
        max_overall = self._settings.max_video_size_mb * 1024 * 1024

        try:
            size_bytes, content_hash = await self._storage.save_stream(
                temp_key, chunks, max_overall
            )
            temp_path = self._storage.resolve_path(temp_key)
            resource_type, mime_type = detect_file_type(safe_name, temp_path)

            type_limit = get_max_size_bytes(resource_type, self._settings)
            if size_bytes > type_limit:
                from backend.app.core.exceptions import ValidationError

                raise ValidationError(
                    message=(
                        f"File exceeds {resource_type.value} limit of {type_limit} bytes."
                    ),
                    details={"resource_type": resource_type.value, "max_bytes": str(type_limit)},
                )

            dup = await self._repo.find_duplicate_by_hash(learner_id, goal_id, content_hash)
            if dup is not None:
                self._storage.delete_resource(temp_key)
                return _build_resource_response(dup[0], dup[1], duplicate=True)

            media_meta_obj: MediaMetadata | None = None
            duration_seconds: float | None = None
            if resource_type in (ResourceType.AUDIO, ResourceType.VIDEO):
                try:
                    inspected = inspect_media_metadata(
                        temp_path, self._settings.ffprobe_timeout_seconds
                    )
                    duration_seconds = inspected.duration_seconds
                except Exception:
                    inspected = None
            else:
                inspected = None

            resource_id = uuid.uuid4()
            version_id = uuid.uuid4()
            ext = Path(safe_name).suffix.lower() or ".bin"
            promoted_key = self._storage.build_artifact_key(
                learner_id, goal_id, resource_id, version_id, f"original{ext}"
            )
            self._storage.promote_temporary_resource(temp_key, promoted_key)

            strategy = select_processing_strategy(
                resource_type=resource_type,
                duration_seconds=duration_seconds,
                media_available=True,
                transcript_available=False,
                dense_sampling_limit_seconds=self._settings.video_dense_sampling_max_duration_seconds,
                segmented_threshold_seconds=self._settings.video_segmented_processing_threshold_seconds,
            )

            resource = Resource(
                resource_id=resource_id,
                learner_id=learner_id,
                goal_id=goal_id,
                title=(title.strip() if title and title.strip() else safe_name),
                resource_type=resource_type,
                original_filename=safe_name,
            )
            version = ResourceVersion(
                version_id=version_id,
                resource_id=resource_id,
                version_number=1,
                content_hash=content_hash,
                storage_key=promoted_key,
                mime_type=mime_type,
                size_bytes=size_bytes,
                acquisition_status=AcquisitionStatus.NOT_REQUIRED,
                ingestion_status=IngestionStatus.PENDING,
                processing_strategy=strategy,
                limitations=[],
            )
            artifact = ResourceArtifact(
                resource_version_id=version_id,
                artifact_type=ArtifactType.ORIGINAL_FILE,
                storage_key=promoted_key,
                content_hash=content_hash,
                mime_type=mime_type,
                size_bytes=size_bytes,
                acquisition_method="direct_upload",
                source_reference=safe_name,
            )
            if inspected is not None:
                media_meta_obj = MediaMetadata(
                    resource_version_id=version_id,
                    duration_seconds=inspected.duration_seconds,
                    width=inspected.width,
                    height=inspected.height,
                    fps=inspected.fps,
                    video_codec=inspected.video_codec,
                    audio_codec=inspected.audio_codec,
                    has_audio=inspected.has_audio,
                    has_video=inspected.has_video,
                    container_format=inspected.container_format,
                    actual_size_bytes=size_bytes,
                    metadata_source=inspected.metadata_source,
                )

            job = ResourceJob(
                resource_id=resource_id,
                resource_version_id=version_id,
                learner_id=learner_id,
                job_type=JobType.RESOURCE_INGESTION,
                status=JobStatus.PENDING,
                max_retries=self._settings.acquisition_max_retries,
            )
            await self._repo.persist_new_resource_bundle(
                resource=resource,
                version=version,
                media_metadata=media_meta_obj,
                artifacts=[artifact],
                job=job,
            )
            return _build_resource_response(resource, version, duplicate=False, job_id=job.job_id)
        except Exception:
            self._storage.delete_resource(temp_key)
            if promoted_key is not None:
                self._storage.delete_resource(promoted_key)
            raise

    async def register_url_resource(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        request: URLRegistrationRequest,
    ) -> URLRegistrationResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.
            request (URLRegistrationRequest):
                Submitted YouTube or website URL payload.

        Processing:
            1. Validate learning goal ownership.
            2. Parse and validate URL (`parse_resource_url()`), rejecting unsafe SSRF targets.
            3. For YouTube URLs, deduplicate by canonical `external_video_id` within goal
               and create a `YOUTUBE_ACQUISITION` job.
            4. For Website URLs, create a `WEBSITE_INGESTION` job (no fetching in Module 3).

        Output:
            URLRegistrationResponse:
                Immediate registration status without blocking on downloads.

        Edge Cases Considered:
            - Returns duplicate=True with existing resource ID when already registered.
        """
        await self.validate_learning_goal_access(learner_id, goal_id)
        resource_type, normalized_url, video_id = parse_resource_url(request.url)

        if resource_type == ResourceType.YOUTUBE and video_id is not None:
            dup = await self._repo.find_duplicate_youtube_resource(learner_id, goal_id, video_id)
            if dup is not None:
                existing_res, existing_ver = dup
                return URLRegistrationResponse(
                    resource_id=existing_res.resource_id,
                    resource_type=existing_res.resource_type,
                    acquisition_status=(
                        existing_ver.acquisition_status
                        if existing_ver
                        else AcquisitionStatus.PENDING
                    ),
                    ingestion_status=(
                        existing_ver.ingestion_status
                        if existing_ver
                        else IngestionStatus.WAITING_FOR_ACQUISITION
                    ),
                    duplicate=True,
                    acquisition_job_id=None,
                )

            resource_id = uuid.uuid4()
            version_id = uuid.uuid4()
            resource = Resource(
                resource_id=resource_id,
                learner_id=learner_id,
                goal_id=goal_id,
                title=(
                    request.title.strip()
                    if request.title and request.title.strip()
                    else f"YouTube Video {video_id}"
                ),
                resource_type=ResourceType.YOUTUBE,
                original_url=request.url.strip(),
                normalized_url=normalized_url,
                external_video_id=video_id,
            )
            version = ResourceVersion(
                version_id=version_id,
                resource_id=resource_id,
                version_number=1,
                acquisition_status=AcquisitionStatus.PENDING,
                ingestion_status=IngestionStatus.WAITING_FOR_ACQUISITION,
                processing_strategy=ProcessingStrategy.UNAVAILABLE,
                limitations=[],
            )
            job = ResourceJob(
                resource_id=resource_id,
                resource_version_id=version_id,
                learner_id=learner_id,
                job_type=JobType.YOUTUBE_ACQUISITION,
                status=JobStatus.PENDING,
                max_retries=self._settings.acquisition_max_retries,
            )
            await self._repo.persist_new_resource_bundle(resource, version, job=job)
            return URLRegistrationResponse(
                resource_id=resource_id,
                resource_type=ResourceType.YOUTUBE,
                acquisition_status=AcquisitionStatus.PENDING,
                ingestion_status=IngestionStatus.WAITING_FOR_ACQUISITION,
                duplicate=False,
                acquisition_job_id=job.job_id,
            )

        # WEBSITE registration
        resource_id = uuid.uuid4()
        version_id = uuid.uuid4()
        resource = Resource(
            resource_id=resource_id,
            learner_id=learner_id,
            goal_id=goal_id,
            title=(
                request.title.strip()
                if request.title and request.title.strip()
                else normalized_url
            ),
            resource_type=ResourceType.WEBSITE,
            original_url=request.url.strip(),
            normalized_url=normalized_url,
        )
        version = ResourceVersion(
            version_id=version_id,
            resource_id=resource_id,
            version_number=1,
            acquisition_status=AcquisitionStatus.NOT_REQUIRED,
            ingestion_status=IngestionStatus.PENDING,
            processing_strategy=ProcessingStrategy.WEBSITE_PROCESSING,
            limitations=["Website content fetching deferred to Module 4."],
        )
        job = ResourceJob(
            resource_id=resource_id,
            resource_version_id=version_id,
            learner_id=learner_id,
            job_type=JobType.WEBSITE_INGESTION,
            status=JobStatus.PENDING,
            max_retries=self._settings.acquisition_max_retries,
        )
        await self._repo.persist_new_resource_bundle(resource, version, job=job)
        return URLRegistrationResponse(
            resource_id=resource_id,
            resource_type=ResourceType.WEBSITE,
            acquisition_status=AcquisitionStatus.NOT_REQUIRED,
            ingestion_status=IngestionStatus.PENDING,
            duplicate=False,
            acquisition_job_id=job.job_id,
        )

    async def list_goal_resources(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> list[ResourceResponse]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            goal_id (uuid.UUID):
                Learning goal ID.

        Processing:
            1. Validate goal ownership.
            2. Fetch active resources and their current versions.

        Output:
            list[ResourceResponse]:
                All active resources linked to the learning goal.

        Edge Cases Considered:
            - Excludes soft-deleted resources.
        """
        await self.validate_learning_goal_access(learner_id, goal_id)
        resources = await self._repo.list_resources_for_goal(learner_id, goal_id)
        responses: list[ResourceResponse] = []
        for res in resources:
            ver = (
                await self._repo.get_version_by_id(res.current_version_id)
                if res.current_version_id
                else None
            )
            responses.append(_build_resource_response(res, ver))
        return responses

    async def get_resource(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Requested resource ID.

        Processing:
            1. Load and authorize the resource.
            2. Load its current version and return `ResourceResponse`.

        Output:
            ResourceResponse:
                Public representation of the resource.

        Edge Cases Considered:
            - Returns 403 for cross-learner access and 404 when deleted/missing.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        version = (
            await self._repo.get_version_by_id(resource.current_version_id)
            if resource.current_version_id
            else None
        )
        return _build_resource_response(resource, version)

    async def list_resource_versions(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> list[ResourceVersionResponse]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Target resource ID.

        Processing:
            1. Authorize resource ownership.
            2. Fetch and serialize version history.

        Output:
            list[ResourceVersionResponse]:
                Ordered version summaries without internal storage paths.

        Edge Cases Considered:
            - Excludes internal filesystem keys from responses.
        """
        await self._require_owned_resource(learner_id, resource_id)
        versions = await self._repo.list_versions(resource_id)
        return [ResourceVersionResponse.model_validate(v) for v in versions]

    async def replace_file_version(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
        filename: str,
        chunks: AsyncIterator[bytes],
    ) -> ResourceVersionResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Existing resource ID to version.
            filename (str):
                Replacement filename.
            chunks (AsyncIterator[bytes]):
                Async stream of replacement file bytes.

        Processing:
            1. Authorize resource ownership and sanitize filename.
            2. Stream bytes to temporary storage, validate signature and size limit.
            3. Compare SHA-256 against current version; if unchanged, clean temp and return it.
            4. Otherwise increment version_number, promote file, create new version/artifact/job,
               and update `resource.current_version_id`.

        Output:
            ResourceVersionResponse:
                Existing version if unchanged, or newly created version snapshot.

        Edge Cases Considered:
            - Preserves previous version rows for provenance and incremental updates.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        safe_name = sanitize_filename(filename)
        temp_key = self._storage.build_temp_key("replace")
        promoted_key: str | None = None

        try:
            size_bytes, content_hash = await self._storage.save_stream(
                temp_key, chunks, self._settings.max_video_size_mb * 1024 * 1024
            )
            temp_path = self._storage.resolve_path(temp_key)
            resource_type, mime_type = detect_file_type(safe_name, temp_path)

            current_ver = (
                await self._repo.get_version_by_id(resource.current_version_id)
                if resource.current_version_id
                else None
            )
            if current_ver is not None and current_ver.content_hash == content_hash:
                self._storage.delete_resource(temp_key)
                return ResourceVersionResponse.model_validate(current_ver)

            versions = await self._repo.list_versions(resource_id)
            next_num = (versions[0].version_number + 1) if versions else 1
            version_id = uuid.uuid4()
            ext = Path(safe_name).suffix.lower() or ".bin"
            promoted_key = self._storage.build_artifact_key(
                learner_id, resource.goal_id, resource_id, version_id, f"original{ext}"
            )
            self._storage.promote_temporary_resource(temp_key, promoted_key)

            strategy = select_processing_strategy(
                resource_type=resource_type,
                media_available=True,
                transcript_available=False,
            )
            new_ver = ResourceVersion(
                version_id=version_id,
                resource_id=resource_id,
                version_number=next_num,
                content_hash=content_hash,
                storage_key=promoted_key,
                mime_type=mime_type,
                size_bytes=size_bytes,
                acquisition_status=AcquisitionStatus.NOT_REQUIRED,
                ingestion_status=IngestionStatus.PENDING,
                processing_strategy=strategy,
                limitations=[],
            )
            artifact = ResourceArtifact(
                resource_version_id=version_id,
                artifact_type=ArtifactType.ORIGINAL_FILE,
                storage_key=promoted_key,
                content_hash=content_hash,
                mime_type=mime_type,
                size_bytes=size_bytes,
                acquisition_method="direct_upload",
                source_reference=safe_name,
            )
            job = ResourceJob(
                resource_id=resource_id,
                resource_version_id=version_id,
                learner_id=learner_id,
                job_type=JobType.RESOURCE_INGESTION,
                status=JobStatus.PENDING,
                max_retries=self._settings.acquisition_max_retries,
            )
            self._session.add(new_ver)
            self._session.add(artifact)
            self._session.add(job)
            resource.current_version_id = version_id
            await self._session.commit()
            await self._session.refresh(new_ver)
            return ResourceVersionResponse.model_validate(new_ver)
        except Exception:
            await self._session.rollback()
            self._storage.delete_resource(temp_key)
            if promoted_key is not None:
                self._storage.delete_resource(promoted_key)
            raise

    async def get_resource_status(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceStatusResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Target resource ID.

        Processing:
            1. Authorize resource and load current version, metadata, and artifacts.
            2. Compute `media_available` and `transcript_available` flags.

        Output:
            ResourceStatusResponse:
                Public status snapshot with separate acquisition and ingestion states.

        Edge Cases Considered:
            - Clearly reports partial acquisitions and recorded limitations.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        version = (
            await self._repo.get_version_by_id(resource.current_version_id)
            if resource.current_version_id
            else None
        )
        if version is None:
            raise ResourceNotFoundError(message="Resource version not found.")

        meta = await self._repo.get_media_metadata(version.version_id)
        artifacts = await self._repo.list_artifacts(version.version_id)
        media_available = any(
            a.artifact_type in (ArtifactType.VIDEO_MEDIA, ArtifactType.ORIGINAL_FILE)
            for a in artifacts
        )
        transcript_available = any(a.artifact_type == ArtifactType.TRANSCRIPT for a in artifacts)

        return ResourceStatusResponse(
            resource_id=resource.resource_id,
            resource_type=resource.resource_type,
            acquisition_status=version.acquisition_status,
            ingestion_status=version.ingestion_status,
            duration_seconds=meta.duration_seconds if meta else None,
            media_available=media_available,
            transcript_available=transcript_available,
            processing_strategy=version.processing_strategy,
            limitations=list(version.limitations),
        )

    async def get_resource_manifest(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> VideoProcessingInput:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Target resource ID.

        Processing:
            1. Authorize resource ownership and load current version, metadata, and artifacts.
            2. Assemble unified `VideoProcessingInput` via `assemble_resource_manifest()`.

        Output:
            VideoProcessingInput:
                Unified contract ready for Module 4 consumption.

        Edge Cases Considered:
            - Works identically for uploaded videos and acquired YouTube videos.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        if resource.current_version_id is None:
            raise ResourceNotFoundError(message="Resource has no current version.")
        version = await self._repo.get_version_by_id(resource.current_version_id)
        if version is None:
            raise ResourceNotFoundError(message="Resource version not found.")
        meta = await self._repo.get_media_metadata(version.version_id)
        artifacts = await self._repo.list_artifacts(version.version_id)
        return assemble_resource_manifest(resource, version, meta, artifacts)

    async def refresh_youtube_resource(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceActionResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                YouTube resource ID to refresh.

        Processing:
            1. Verify ownership and confirm resource_type is YOUTUBE.
            2. Enqueue a new `YOUTUBE_ACQUISITION` job if none is currently active.

        Output:
            ResourceActionResponse:
                Confirmation with queued job ID.

        Edge Cases Considered:
            - Rejects non-YouTube resources with ConflictError.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        if resource.resource_type != ResourceType.YOUTUBE or resource.current_version_id is None:
            raise ConflictError(message="Only YouTube resources can be refreshed.")

        if await self._repo.has_active_job(
            resource.current_version_id, JobType.YOUTUBE_ACQUISITION
        ):
            return ResourceActionResponse(
                resource_id=resource_id,
                action="refresh",
                status="already_queued",
                detail="An acquisition job is already pending or running.",
            )

        job = await self._repo.create_job(
            ResourceJob(
                resource_id=resource_id,
                resource_version_id=resource.current_version_id,
                learner_id=learner_id,
                job_type=JobType.YOUTUBE_ACQUISITION,
                status=JobStatus.PENDING,
                max_retries=self._settings.acquisition_max_retries,
            )
        )
        return ResourceActionResponse(
            resource_id=resource_id,
            action="refresh",
            status="queued",
            job_id=job.job_id,
            detail="Refresh acquisition job queued.",
        )

    async def retry_resource_job(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceActionResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Target resource ID.

        Processing:
            1. Authorize resource ownership and locate latest job.
            2. If FAILED or CANCELLED, queue a fresh PENDING job of the same type.

        Output:
            ResourceActionResponse:
                Retry outcome with new job ID if queued.

        Edge Cases Considered:
            - Rejects retry when no retryable failed/cancelled job exists.
        """
        await self._require_owned_resource(learner_id, resource_id)
        latest = await self._repo.get_latest_job(resource_id)
        if latest is None or latest.status not in (JobStatus.FAILED, JobStatus.CANCELLED):
            raise ConflictError(message="No failed or cancelled job available to retry.")

        new_job = await self._repo.create_job(
            ResourceJob(
                resource_id=resource_id,
                resource_version_id=latest.resource_version_id,
                learner_id=learner_id,
                job_type=latest.job_type,
                status=JobStatus.PENDING,
                max_retries=self._settings.acquisition_max_retries,
            )
        )
        return ResourceActionResponse(
            resource_id=resource_id,
            action="retry",
            status="queued",
            job_id=new_job.job_id,
            detail=f"Retry job queued for {latest.job_type.value}.",
        )

    async def cancel_resource_jobs(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceActionResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Target resource ID.

        Processing:
            1. Authorize resource ownership.
            2. Cancel pending jobs immediately and flag active jobs cooperatively.

        Output:
            ResourceActionResponse:
                Summary of cancellation request.

        Edge Cases Considered:
            - Clearly distinguishes cancellation requested from cancellation confirmed.
        """
        await self._require_owned_resource(learner_id, resource_id)
        count = await self._repo.cancel_resource_jobs(resource_id)
        return ResourceActionResponse(
            resource_id=resource_id,
            action="cancel",
            status="cancellation_requested" if count > 0 else "no_active_jobs",
            detail=f"Cancellation processed for {count} job(s).",
        )

    async def delete_resource(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> ResourceActionResponse:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID.
            resource_id (uuid.UUID):
                Resource ID to delete.

        Processing:
            1. Authorize resource ownership.
            2. Soft-delete resource (`deleted_at = now`).
            3. Cancel pending jobs and flag active jobs cooperatively.
            4. Remove stored artifact files referenced by all versions of the resource.

        Output:
            ResourceActionResponse:
                Deletion confirmation noting downstream graph deletion is deferred.

        Edge Cases Considered:
            - Prevents active workers from committing new artifacts to the deleted resource.
        """
        resource = await self._require_owned_resource(learner_id, resource_id)
        await self._repo.soft_delete_resource(resource)
        cancelled = await self._repo.cancel_resource_jobs(resource_id)

        versions = await self._repo.list_versions(resource_id)
        for ver in versions:
            artifacts = await self._repo.list_artifacts(ver.version_id)
            for art in artifacts:
                self._storage.delete_resource(art.storage_key)

        return ResourceActionResponse(
            resource_id=resource_id,
            action="delete",
            status="deleted",
            detail=(
                f"Resource marked deleted and {cancelled} active/pending job(s) cancelled. "
                "Downstream knowledge graph cleanup belongs to future modules."
            ),
        )
