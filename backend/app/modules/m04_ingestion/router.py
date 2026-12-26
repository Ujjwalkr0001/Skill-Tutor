"""FastAPI router exposing Module 4 ingestion execution and artifact retrieval."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m02_learner_profile.auth import get_current_learner
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m03_resources.service import ResourceService
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.orchestration.ingestion_pipeline import (
    execute_ingestion_pipeline,
)
from backend.app.modules.m04_ingestion.repository import IngestionRepository
from backend.app.modules.m04_ingestion.schemas import IngestionResult, SourceArtifact

router = APIRouter(prefix="/api/v1/resources", tags=["Ingestion"])


def _get_storage(request: Request, settings: AppSettings) -> LocalStorageProvider:
    """
    Input:
        request (Request):
            Incoming FastAPI request.
        settings (AppSettings):
            Application settings fallback.

    Processing:
        1. Return `request.app.state.storage` if initialized, else create a new
           `LocalStorageProvider(settings.storage_root_dir)`.

    Output:
        LocalStorageProvider:
            Active storage provider instance.

    Edge Cases Considered:
        - Supports unit tests without pre-attached storage state.
    """
    storage = getattr(request.app.state, "storage", None)
    if isinstance(storage, LocalStorageProvider):
        return storage
    return LocalStorageProvider(settings.storage_root_dir)


@router.post(
    "/{resource_id}/ingest",
    response_model=IngestionResult,
    summary="Run Module 4 multimodal ingestion on a resource",
)
async def ingest_resource_endpoint(
    resource_id: uuid.UUID,
    request: Request,
    current_learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> IngestionResult:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier owned by the authenticated learner.
        request (Request):
            Incoming FastAPI request.
        current_learner (Learner):
            Authenticated learner.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Build the unified Module 3 `VideoProcessingInput` manifest (enforces ownership).
        2. Execute `execute_ingestion_pipeline(manifest, storage)`.
        3. Persist resulting `SourceArtifact` rows and `IngestionRunRecord`.

    Output:
        IngestionResult:
            Summary counts, statuses, warnings, and per-stage timings.

    Edge Cases Considered:
        - Returns 403 for cross-learner access and 404 when deleted/missing.
    """
    storage = _get_storage(request, settings)
    r_service = ResourceService(session, storage, settings)
    manifest = await r_service.get_resource_manifest(current_learner.learner_id, resource_id)

    output = execute_ingestion_pipeline(manifest=manifest, storage=storage)
    ing_repo = IngestionRepository(session)
    await ing_repo.persist_ingestion_artifacts(
        resource_version_id=manifest.resource_version_id,
        artifacts=output.artifacts,
        result=output.result,
    )
    return output.result


@router.get(
    "/{resource_id}/artifacts",
    response_model=list[SourceArtifact],
    summary="List extracted SourceArtifacts for a resource",
)
async def list_resource_artifacts_endpoint(
    resource_id: uuid.UUID,
    request: Request,
    current_learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> list[SourceArtifact]:
    """
    Input:
        resource_id (uuid.UUID):
            Target resource identifier.
        request (Request):
            Incoming FastAPI request.
        current_learner (Learner):
            Authenticated learner.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Verify resource ownership via `ResourceService.get_resource()`.
        2. Load persisted `ExtractedSourceArtifact` records and validate as `SourceArtifact`.

    Output:
        list[SourceArtifact]:
            Ordered list of provenance-tagged extracted evidence artifacts.

    Edge Cases Considered:
        - Returns an empty list if ingestion has not yet run for the resource.
    """
    storage = _get_storage(request, settings)
    r_service = ResourceService(session, storage, settings)
    await r_service.get_resource(current_learner.learner_id, resource_id)

    ing_repo = IngestionRepository(session)
    rows = await ing_repo.list_artifacts_for_resource(resource_id)
    return [SourceArtifact.model_validate(row.payload) for row in rows]
