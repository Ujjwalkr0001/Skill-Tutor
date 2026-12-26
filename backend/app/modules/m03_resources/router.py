"""FastAPI router exposing Module 3 resource management and acquisition endpoints."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m02_learner_profile.auth import get_current_learner
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m03_resources.schemas import (
    ResourceActionResponse,
    ResourceResponse,
    ResourceStatusResponse,
    ResourceVersionResponse,
    URLRegistrationRequest,
    URLRegistrationResponse,
)
from backend.app.modules.m03_resources.service import ResourceService
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider

router = APIRouter(prefix="/api/v1", tags=["Resources"])

_UPLOAD_CHUNK_SIZE = 1024 * 1024


async def _iter_upload_chunks(upload_file: UploadFile) -> AsyncIterator[bytes]:
    """
    Input:
        upload_file (UploadFile):
            FastAPI streaming multipart file handle.

    Processing:
        1. Read bytes asynchronously in 1 MB chunks until EOF.
        2. Yield each non-empty chunk to the storage stream writer.

    Output:
        AsyncIterator[bytes]:
            Stream of uploaded byte chunks.

    Edge Cases Considered:
        - Avoids loading large video uploads completely into RAM.
    """
    while chunk := await upload_file.read(_UPLOAD_CHUNK_SIZE):
        yield chunk


def _get_service(
    request: Request,
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> ResourceService:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Reuse `app.state.storage` if initialized during lifespan; otherwise
           instantiate `LocalStorageProvider(settings.storage_root_dir)`.
        2. Return `ResourceService(session, storage, settings)`.

    Output:
        ResourceService:
            Initialized resource service scoped to the request.

    Edge Cases Considered:
        - Supports unit tests that mount the router without custom storage setup.
    """
    storage = getattr(request.app.state, "storage", None)
    if not isinstance(storage, LocalStorageProvider):
        storage = LocalStorageProvider(settings.storage_root_dir)
    return ResourceService(session, storage, settings)


@router.post(
    "/learners/me/goals/{goal_id}/resources/files",
    response_model=ResourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a file resource for a learning goal",
)
async def upload_resource_file(
    goal_id: uuid.UUID,
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceResponse:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        file (UploadFile):
            Multipart uploaded file.
        title (str | None):
            Optional display title for the resource.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Stream upload chunks via `_iter_upload_chunks(file)` into
           `service.upload_file_resource()`.

    Output:
        ResourceResponse:
            Registered resource summary (HTTP 201).

    Edge Cases Considered:
        - Always closes `file` in a finally block.
    """
    try:
        return await service.upload_file_resource(
            learner_id=current_learner.learner_id,
            goal_id=goal_id,
            filename=file.filename or "",
            chunks=_iter_upload_chunks(file),
            title=title,
        )
    finally:
        await file.close()


@router.post(
    "/learners/me/goals/{goal_id}/resources/urls",
    response_model=URLRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a YouTube or website URL resource",
)
async def register_resource_url(
    goal_id: uuid.UUID,
    request: URLRegistrationRequest,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> URLRegistrationResponse:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        request (URLRegistrationRequest):
            URL registration payload.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Delegate URL validation, deduplication, and background job creation to
           `service.register_url_resource()`.

    Output:
        URLRegistrationResponse:
            Immediate registration response with PENDING acquisition status for YouTube.

    Edge Cases Considered:
        - Never downloads remote video inside the HTTP request handler.
    """
    return await service.register_url_resource(current_learner.learner_id, goal_id, request)


@router.get(
    "/learners/me/goals/{goal_id}/resources",
    response_model=list[ResourceResponse],
    summary="List resources for a learning goal",
)
async def list_goal_resources_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> list[ResourceResponse]:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Fetch active resources linked to `goal_id`.

    Output:
        list[ResourceResponse]:
            List of resources owned by the authenticated learner.

    Edge Cases Considered:
        - Returns 403 if the learning goal belongs to another learner.
    """
    return await service.list_goal_resources(current_learner.learner_id, goal_id)


@router.get(
    "/resources/{resource_id}",
    response_model=ResourceResponse,
    summary="Get a single resource",
)
async def get_resource_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Load and authorize the resource via `service.get_resource()`.

    Output:
        ResourceResponse:
            Public resource details.

    Edge Cases Considered:
        - Returns 403 for cross-learner access and 404 when deleted/missing.
    """
    return await service.get_resource(current_learner.learner_id, resource_id)


@router.get(
    "/resources/{resource_id}/versions",
    response_model=list[ResourceVersionResponse],
    summary="List versions of a resource",
)
async def list_resource_versions_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> list[ResourceVersionResponse]:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Fetch version history via `service.list_resource_versions()`.

    Output:
        list[ResourceVersionResponse]:
            Ordered version summaries.

    Edge Cases Considered:
        - Excludes internal filesystem paths from version responses.
    """
    return await service.list_resource_versions(current_learner.learner_id, resource_id)


@router.post(
    "/resources/{resource_id}/versions",
    response_model=ResourceVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a replacement version for an existing file resource",
)
async def replace_resource_version_endpoint(
    resource_id: uuid.UUID,
    file: UploadFile = File(...),
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceVersionResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Existing resource identifier.
        file (UploadFile):
            Replacement uploaded file.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Stream replacement file into `service.replace_file_version()`.

    Output:
        ResourceVersionResponse:
            Existing version if content unchanged, or newly created version.

    Edge Cases Considered:
        - Closes uploaded file handle safely on completion or error.
    """
    try:
        return await service.replace_file_version(
            learner_id=current_learner.learner_id,
            resource_id=resource_id,
            filename=file.filename or "",
            chunks=_iter_upload_chunks(file),
        )
    finally:
        await file.close()


@router.post(
    "/resources/{resource_id}/refresh",
    response_model=ResourceActionResponse,
    summary="Queue a refresh acquisition for a YouTube resource",
)
async def refresh_resource_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceActionResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target YouTube resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Delegate refresh queuing to `service.refresh_youtube_resource()`.

    Output:
        ResourceActionResponse:
            Action status and job ID if newly queued.

    Edge Cases Considered:
        - Rejects non-YouTube resources with HTTP 409.
    """
    return await service.refresh_youtube_resource(current_learner.learner_id, resource_id)


@router.get(
    "/resources/{resource_id}/status",
    response_model=ResourceStatusResponse,
    summary="Get resource acquisition and ingestion status",
)
async def get_resource_status_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceStatusResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Retrieve separate acquisition/ingestion statuses and artifact flags.

    Output:
        ResourceStatusResponse:
            Status summary with limitations and processing strategy.

    Edge Cases Considered:
        - Explicitly reports partial acquisitions and missing visual/transcript artifacts.
    """
    return await service.get_resource_status(current_learner.learner_id, resource_id)


@router.post(
    "/resources/{resource_id}/retry",
    response_model=ResourceActionResponse,
    summary="Retry a failed or cancelled resource job",
)
async def retry_resource_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceActionResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Enqueue a retry job via `service.retry_resource_job()`.

    Output:
        ResourceActionResponse:
            Retry confirmation and new job ID.

    Edge Cases Considered:
        - Rejects retry with HTTP 409 when latest job is not FAILED or CANCELLED.
    """
    return await service.retry_resource_job(current_learner.learner_id, resource_id)


@router.post(
    "/resources/{resource_id}/cancel",
    response_model=ResourceActionResponse,
    summary="Cancel pending or active jobs for a resource",
)
async def cancel_resource_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceActionResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Cancel pending jobs and flag active jobs cooperatively.

    Output:
        ResourceActionResponse:
            Cancellation outcome.

    Edge Cases Considered:
        - Distinguishes cooperative cancellation request from confirmed completion.
    """
    return await service.cancel_resource_jobs(current_learner.learner_id, resource_id)


@router.delete(
    "/resources/{resource_id}",
    response_model=ResourceActionResponse,
    summary="Delete a resource and cancel its jobs",
)
async def delete_resource_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: ResourceService = Depends(_get_service),
) -> ResourceActionResponse:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (ResourceService):
            Injected resource service.

    Processing:
        1. Soft-delete resource, cancel pending/active jobs, and delete stored artifacts.

    Output:
        ResourceActionResponse:
            Deletion confirmation.

    Edge Cases Considered:
        - Prevents cross-learner deletion with HTTP 403.
    """
    return await service.delete_resource(current_learner.learner_id, resource_id)
