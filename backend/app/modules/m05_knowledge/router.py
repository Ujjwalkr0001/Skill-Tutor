"""FastAPI router exposing Module 5 knowledge processing, search, and coverage APIs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.database import get_database_session
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m02_learner_profile.auth import get_current_learner
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m05_knowledge.schemas import (
    KnowledgeCoverageReport,
    KnowledgeProcessingResult,
    KnowledgeSearchResult,
    MultimodalKnowledgeUnit,
)
from backend.app.modules.m05_knowledge.service import KnowledgeService

router = APIRouter(prefix="/api/v1", tags=["Knowledge"])


def _get_service(
    request: Request,
    session: AsyncSession = Depends(get_database_session),
    settings: AppSettings = Depends(get_app_settings),
) -> KnowledgeService:
    """
    Input:
        request (Request):
            Incoming FastAPI HTTP request.
        session (AsyncSession):
            Request-scoped async database session.
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Reuse `app.state.storage` if present, else construct LocalStorageProvider.
        2. Return initialized `KnowledgeService`.

    Output:
        KnowledgeService:
            Scoped knowledge processing and retrieval service.

    Edge Cases Considered:
        - Works in unit tests without pre-attached storage state.
    """
    storage = getattr(request.app.state, "storage", None)
    if not isinstance(storage, LocalStorageProvider):
        storage = LocalStorageProvider(settings.storage_root_dir)
    return KnowledgeService(session, storage, settings)


@router.post(
    "/resources/{resource_id}/knowledge/process",
    response_model=KnowledgeProcessingResult,
    summary="Process Module 4 artifacts into knowledge units and FAISS index",
)
async def process_resource_knowledge_endpoint(
    resource_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: KnowledgeService = Depends(_get_service),
) -> KnowledgeProcessingResult:
    """
    Input:
        resource_id (uuid.UUID):
            Ingested resource identifier.
        current_learner (Learner):
            Authenticated learner.
        service (KnowledgeService):
            Injected knowledge service.

    Processing:
        1. Delegate chunking, linking, quality analysis, embedding, FAISS publishing,
           and change-set creation to `service.process_resource_knowledge()`.

    Output:
        KnowledgeProcessingResult:
            Summary counts, index generation, change_set_id, and stage timings.

    Edge Cases Considered:
        - Returns 404 when no Module 4 SourceArtifacts exist yet.
    """
    return await service.process_resource_knowledge(current_learner.learner_id, resource_id)


@router.get(
    "/learners/me/goals/{goal_id}/knowledge/search",
    response_model=list[KnowledgeSearchResult],
    summary="Search indexed knowledge units for a learning goal",
)
async def search_knowledge_endpoint(
    goal_id: uuid.UUID,
    q: str = Query(..., min_length=1, max_length=500),
    top_k: int = Query(default=5, ge=1, le=50),
    current_learner: Learner = Depends(get_current_learner),
    service: KnowledgeService = Depends(_get_service),
) -> list[KnowledgeSearchResult]:
    """
    Input:
        goal_id (uuid.UUID):
            Learning goal scoping the search index.
        q (str):
            Natural-language search query.
        top_k (int):
            Maximum ranked results to return.
        current_learner (Learner):
            Authenticated learner.
        service (KnowledgeService):
            Injected knowledge service.

    Processing:
        1. Execute isolated semantic retrieval via `service.search_knowledge_units()`.

    Output:
        list[KnowledgeSearchResult]:
            Ranked matching knowledge units with scores and index generation.

    Edge Cases Considered:
        - Strictly enforces learner and goal ownership before vector search.
    """
    return await service.search_knowledge_units(
        current_learner.learner_id, goal_id, q, top_k=top_k
    )


@router.get(
    "/learners/me/goals/{goal_id}/knowledge/coverage",
    response_model=KnowledgeCoverageReport,
    summary="Analyze preliminary knowledge coverage for a learning goal",
)
async def get_coverage_endpoint(
    goal_id: uuid.UUID,
    current_learner: Learner = Depends(get_current_learner),
    service: KnowledgeService = Depends(_get_service),
) -> KnowledgeCoverageReport:
    """
    Input:
        goal_id (uuid.UUID):
            Learning goal identifier.
        current_learner (Learner):
            Authenticated learner.
        service (KnowledgeService):
            Injected knowledge service.

    Processing:
        1. Compute preliminary coverage via `service.get_coverage_report()`.

    Output:
        KnowledgeCoverageReport:
            Available types, instructional roles, gaps, and coverage status.

    Edge Cases Considered:
        - Returns INSUFFICIENT cleanly when no units are indexed.
    """
    return await service.get_coverage_report(current_learner.learner_id, goal_id)


@router.get(
    "/knowledge/{knowledge_unit_id}",
    response_model=MultimodalKnowledgeUnit,
    summary="Retrieve a single MultimodalKnowledgeUnit by ID",
)
async def get_knowledge_unit_endpoint(
    knowledge_unit_id: str,
    current_learner: Learner = Depends(get_current_learner),
    service: KnowledgeService = Depends(_get_service),
) -> MultimodalKnowledgeUnit:
    """
    Input:
        knowledge_unit_id (str):
            Target knowledge unit identifier.
        current_learner (Learner):
            Authenticated learner.
        service (KnowledgeService):
            Injected knowledge service.

    Processing:
        1. Retrieve the unit owned by `current_learner.learner_id`.

    Output:
        MultimodalKnowledgeUnit:
            Full structured knowledge unit with linked provenance.

    Edge Cases Considered:
        - Returns 404 for unknown or cross-learner unit IDs.
    """
    return await service.get_knowledge_unit(current_learner.learner_id, knowledge_unit_id)
