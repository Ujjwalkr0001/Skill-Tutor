"""FastAPI REST endpoints for Module 07 personalized curriculum and learning paths."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.database import get_database_session
from backend.app.modules.m02_learner_profile.auth import get_current_learner
from backend.app.modules.m02_learner_profile.models import Learner
from backend.app.modules.m07_curriculum.schemas import (
    CoverageReport,
    Curriculum,
    CurriculumChangeSet,
    CurriculumGenerateRequest,
    LearningModule,
    LearningPaceUpdateRequest,
    LearningPathReviseRequest,
    Lesson,
    LessonContextBundle,
    PaceDecision,
    PracticalTask,
)
from backend.app.modules.m07_curriculum.service import CurriculumService

router = APIRouter(prefix="/api/v1", tags=["Module 7 - Curriculum & Learning Path"])


@router.post(
    "/goals/{goal_id}/curriculum/generate",
    response_model=Curriculum,
    status_code=status.HTTP_201_CREATED,
    summary="Generate personalized curriculum from procedural knowledge graph",
)
async def generate_curriculum_endpoint(
    goal_id: uuid.UUID,
    request: CurriculumGenerateRequest,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> Curriculum:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        request (CurriculumGenerateRequest):
            Generation configuration including graph version.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped async database session.

    Processing:
        1. Instantiate `CurriculumService` and invoke `generate_curriculum()`.

    Output:
        Curriculum:
            Newly generated and persisted personalized curriculum.

    Edge Cases Considered:
        - Enforces authenticated learner ownership strictly.
    """
    service = CurriculumService(session)
    return await service.generate_curriculum(learner.learner_id, goal_id, request)


@router.get(
    "/goals/{goal_id}/curriculum",
    response_model=Curriculum,
    summary="Get active curriculum for a learning goal",
)
async def get_goal_curriculum_endpoint(
    goal_id: uuid.UUID,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> Curriculum:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Return active curriculum for the authenticated learner's goal.

    Output:
        Curriculum:
            Active Curriculum aggregate.

    Edge Cases Considered:
        - Returns 404 when no active curriculum exists yet.
    """
    service = CurriculumService(session)
    return await service.get_active_curriculum(learner.learner_id, goal_id)


@router.get(
    "/curricula/{curriculum_id}/modules",
    response_model=list[LearningModule],
    summary="List ordered modules in a curriculum",
)
async def list_curriculum_modules_endpoint(
    curriculum_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> list[LearningModule]:
    """
    Input:
        curriculum_id (str):
            Target curriculum identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Load and return ordered `LearningModule` items owned by the learner.

    Output:
        list[LearningModule]:
            Ordered modules belonging to the curriculum.

    Edge Cases Considered:
        - Returns 404 if curriculum is missing or owned by another learner.
    """
    service = CurriculumService(session)
    return await service.get_modules(learner.learner_id, curriculum_id)


@router.get(
    "/modules/{module_id}/lessons",
    response_model=list[Lesson],
    summary="List ordered lessons inside a learning module",
)
async def list_module_lessons_endpoint(
    module_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> list[Lesson]:
    """
    Input:
        module_id (str):
            Target learning module identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Query lessons belonging to `module_id` owned by `learner`.

    Output:
        list[Lesson]:
            Ordered lessons inside the module.

    Edge Cases Considered:
        - Returns `[]` cleanly for unknown or unauthorized module IDs.
    """
    service = CurriculumService(session)
    return await service.get_lessons(learner.learner_id, module_id)


@router.get(
    "/lessons/{lesson_id}/tasks",
    response_model=list[PracticalTask],
    summary="List practical tasks attached to a lesson",
)
async def list_lesson_tasks_endpoint(
    lesson_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> list[PracticalTask]:
    """
    Input:
        lesson_id (str):
            Target lesson identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Fetch practical tasks scoped to `learner` and `lesson_id`.

    Output:
        list[PracticalTask]:
            Practical tasks with cross-modal Module 6 references.

    Edge Cases Considered:
        - Returns `[]` cleanly when lesson has no practical tasks.
    """
    service = CurriculumService(session)
    return await service.get_tasks(learner.learner_id, lesson_id)


@router.get(
    "/lessons/{lesson_id}/context",
    response_model=LessonContextBundle,
    summary="Build bounded teaching context bundle for a lesson",
)
async def get_lesson_context_endpoint(
    lesson_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> LessonContextBundle:
    """
    Input:
        lesson_id (str):
            Target lesson identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Assemble bounded `LessonContextBundle` for downstream AI teachers.

    Output:
        LessonContextBundle:
            Compact teaching context with preferences and tasks.

    Edge Cases Considered:
        - Returns 404 when lesson is absent or belongs to another learner.
    """
    service = CurriculumService(session)
    return await service.get_lesson_context(learner.learner_id, lesson_id)


@router.get(
    "/goals/{goal_id}/learning-path",
    response_model=Curriculum,
    summary="Get active sequenced learning path for a goal",
)
async def get_learning_path_endpoint(
    goal_id: uuid.UUID,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> Curriculum:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Return active sequenced curriculum representing the learner's path.

    Output:
        Curriculum:
            Active sequenced learning path.

    Edge Cases Considered:
        - Reuses strict ownership validation of `get_active_curriculum()`.
    """
    service = CurriculumService(session)
    return await service.get_active_curriculum(learner.learner_id, goal_id)


@router.post(
    "/goals/{goal_id}/learning-path/revise",
    response_model=tuple[Curriculum, CurriculumChangeSet],
    summary="Incrementally revise learning path after graph or preference changes",
)
async def revise_learning_path_endpoint(
    goal_id: uuid.UUID,
    request: LearningPathReviseRequest,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> tuple[Curriculum, CurriculumChangeSet]:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        request (LearningPathReviseRequest):
            Incremental change descriptor.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Revise active curriculum without discarding stable unaffected modules.

    Output:
        tuple[Curriculum, CurriculumChangeSet]:
            Updated versioned curriculum and revision change set.

    Edge Cases Considered:
        - Returns 404 if no active curriculum exists yet for the goal.
    """
    service = CurriculumService(session)
    return await service.revise_learning_path(learner.learner_id, goal_id, request)


@router.post(
    "/goals/{goal_id}/learning-preferences",
    response_model=PaceDecision,
    summary="Update adaptive learning pace preferences and signals",
)
async def update_learning_pace_endpoint(
    goal_id: uuid.UUID,
    request: LearningPaceUpdateRequest,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> PaceDecision:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        request (LearningPaceUpdateRequest):
            Learner pace signals or explicit preference updates.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Compute and persist an explainable `PaceDecision`.

    Output:
        PaceDecision:
            Recommended speaking pace, assistance level, and lesson duration.

    Edge Cases Considered:
        - Never skips fundamentals solely on speed when mistakes are present.
    """
    service = CurriculumService(session)
    return await service.update_learning_pace(learner.learner_id, goal_id, request)


@router.get(
    "/curricula/{curriculum_id}/coverage",
    response_model=CoverageReport,
    summary="Get source-grounded coverage report for a curriculum",
)
async def get_curriculum_coverage_endpoint(
    curriculum_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> CoverageReport:
    """
    Input:
        curriculum_id (str):
            Target curriculum identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Fetch coverage report verifying learner ownership.

    Output:
        CoverageReport:
            Competency coverage counts and identified gaps.

    Edge Cases Considered:
        - Returns 404 for unknown or cross-learner curricula.
    """
    service = CurriculumService(session)
    return await service.get_coverage(learner.learner_id, curriculum_id)


@router.get(
    "/curricula/{curriculum_id}/versions",
    response_model=list[Curriculum],
    summary="List curriculum version history",
)
async def list_curriculum_versions_endpoint(
    curriculum_id: str,
    learner: Learner = Depends(get_current_learner),
    session: AsyncSession = Depends(get_database_session),
) -> list[Curriculum]:
    """
    Input:
        curriculum_id (str):
            Target curriculum identifier.
        learner (Learner):
            Authenticated learner identity.
        session (AsyncSession):
            Request-scoped database session.

    Processing:
        1. Return all stored curriculum versions for the owning goal newest-first.

    Output:
        list[Curriculum]:
            Version history list.

    Edge Cases Considered:
        - Enforces learner ownership strictly.
    """
    service = CurriculumService(session)
    return await service.get_versions(learner.learner_id, curriculum_id)
