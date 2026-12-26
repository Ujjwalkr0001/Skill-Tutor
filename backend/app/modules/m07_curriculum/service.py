"""Service layer orchestrating Module 07 curriculum generation, pacing, and revision."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.exceptions import ResourceNotFoundError
from backend.app.modules.m02_learner_profile.context_builder import get_learner_context
from backend.app.modules.m02_learner_profile.repository import LearnerRepository
from backend.app.modules.m05_knowledge.repository import KnowledgeRepository
from backend.app.modules.m06_graph.graph.graph_builder import build_procedural_graph_snapshot
from backend.app.modules.m07_curriculum.analysis import build_learner_curriculum_context
from backend.app.modules.m07_curriculum.config import CurriculumConfig
from backend.app.modules.m07_curriculum.enums import AssistanceLevel
from backend.app.modules.m07_curriculum.generation import (
    build_lesson_context_bundle,
    generate_curriculum_from_graph,
)
from backend.app.modules.m07_curriculum.planning import evaluate_adaptive_pace
from backend.app.modules.m07_curriculum.repository import CurriculumRepository
from backend.app.modules.m07_curriculum.revision import revise_curriculum_incrementally
from backend.app.modules.m07_curriculum.schemas import (
    ColdStartMasteryProvider,
    CoverageReport,
    Curriculum,
    CurriculumChangeSet,
    CurriculumGenerateRequest,
    LearningModule,
    LearningPaceContext,
    LearningPaceUpdateRequest,
    LearningPathReviseRequest,
    Lesson,
    LessonContextBundle,
    MasteryEvidenceProvider,
    PaceDecision,
    PracticalTask,
)
from backend.app.modules.m07_curriculum.validation import validate_curriculum


class CurriculumService:
    """High-level orchestration for personalized curriculum generation and adaptation."""

    def __init__(
        self,
        session: AsyncSession,
        config: CurriculumConfig | None = None,
        mastery_provider: MasteryEvidenceProvider | None = None,
    ) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.
            config (CurriculumConfig | None):
                Optional Module 07 configuration.
            mastery_provider (MasteryEvidenceProvider | None):
                Optional verified mastery provider (defaults to ColdStartMasteryProvider).

        Processing:
            1. Initialize repositories for Modules 2, 5, and 7.
            2. Store config and mastery provider.

        Output:
            None: Initializes CurriculumService.

        Edge Cases Considered:
            - Defaults safely to cold-start mastery provider returning UNKNOWN.
        """
        self._session = session
        self._config = config or CurriculumConfig()
        self._mastery_provider = mastery_provider or ColdStartMasteryProvider()
        self._learner_repo = LearnerRepository(session)
        self._k_repo = KnowledgeRepository(session)
        self._c_repo = CurriculumRepository(session)

    async def _load_learner_context(self, learner_id: uuid.UUID, goal_id: uuid.UUID):
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier.

        Processing:
            1. Delegate to Module 2 `get_learner_context()` enforcing ownership and active status.

        Output:
            LearnerContext:
                Validated learner profile context.

        Edge Cases Considered:
            - Propagates 404 (missing), 403 (ownership), and 409 (archived goal) errors.
        """
        return await get_learner_context(self._learner_repo, learner_id, goal_id)

    async def generate_curriculum(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        request: CurriculumGenerateRequest,
    ) -> Curriculum:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.
            request (CurriculumGenerateRequest):
                Generation options including graph version.

        Processing:
            1. Load validated Module 2 `LearnerContext`.
            2. Load active Module 5 knowledge units and build Module 6 graph snapshot.
            3. Build cold-start `LearnerCurriculumContext`.
            4. Generate, validate, and persist new versioned `Curriculum`.

        Output:
            Curriculum:
                Persisted active curriculum aggregate.

        Edge Cases Considered:
            - Handles goals with zero knowledge units by returning an explicit
              INSUFFICIENT coverage curriculum instead of fabricating lessons.
        """
        m2_ctx = await self._load_learner_context(learner_id, goal_id)
        units = await self._k_repo.list_active_units_for_goal(learner_id, goal_id)
        snapshot = build_procedural_graph_snapshot(
            learner_id=learner_id,
            goal_id=goal_id,
            target_skill=m2_ctx.skill_name,
            learning_objective=m2_ctx.learning_objective,
            knowledge_units=units,
            graph_version=request.graph_version,
        )
        node_ids = [n.node_id for n in snapshot.nodes]
        curr_ctx = await build_learner_curriculum_context(
            m2_ctx, node_ids, self._mastery_provider
        )
        existing = await self._c_repo.get_active_curriculum(learner_id, goal_id)
        next_version = (existing.version + 1) if existing else 1

        curriculum = generate_curriculum_from_graph(
            snapshot=snapshot,
            learner_context=curr_ctx,
            config=self._config,
            version=next_version,
            include_optional_reviews=request.include_optional_reviews,
        )
        report = validate_curriculum(curriculum)
        if not report.is_valid:
            curriculum.limitations.extend(report.errors)

        await self._c_repo.persist_curriculum(curriculum)
        return curriculum

    async def get_active_curriculum(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> Curriculum:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Validate goal ownership and fetch active curriculum; raise 404 if missing.

        Output:
            Curriculum:
                Active curriculum aggregate.

        Edge Cases Considered:
            - Prevents cross-learner access.
        """
        await self._load_learner_context(learner_id, goal_id)
        curr = await self._c_repo.get_active_curriculum(learner_id, goal_id)
        if curr is None:
            raise ResourceNotFoundError(
                message="No active curriculum found for this goal.",
                details={"goal_id": str(goal_id)},
            )
        return curr

    async def get_modules(
        self,
        learner_id: uuid.UUID,
        curriculum_id: str,
    ) -> list[LearningModule]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            curriculum_id (str):
                Target curriculum identifier.

        Processing:
            1. Load curriculum verifying ownership and return its ordered modules.

        Output:
            list[LearningModule]:
                Ordered learning modules.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if curriculum is absent or owned by another learner.
        """
        curr = await self._c_repo.get_curriculum_by_id(learner_id, curriculum_id)
        if curr is None:
            raise ResourceNotFoundError(message="Curriculum not found.")
        return curr.modules

    async def get_lessons(
        self,
        learner_id: uuid.UUID,
        module_id: str,
    ) -> list[Lesson]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            module_id (str):
                Target learning module identifier.

        Processing:
            1. Lookup lessons strictly owned by `learner_id`.

        Output:
            list[Lesson]:
                Ordered lessons inside the module.

        Edge Cases Considered:
            - Returns `[]` cleanly when module is not found.
        """
        return await self._c_repo.find_lessons_for_module(learner_id, module_id)

    async def get_tasks(
        self,
        learner_id: uuid.UUID,
        lesson_id: str,
    ) -> list[PracticalTask]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            lesson_id (str):
                Target lesson identifier.

        Processing:
            1. Lookup practical tasks attached to the lesson owned by `learner_id`.

        Output:
            list[PracticalTask]:
                Practical tasks for the lesson.

        Edge Cases Considered:
            - Returns `[]` if lesson has no tasks or is not owned by caller.
        """
        return await self._c_repo.find_tasks_for_lesson(learner_id, lesson_id)

    async def get_lesson_context(
        self,
        learner_id: uuid.UUID,
        lesson_id: str,
    ) -> LessonContextBundle:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            lesson_id (str):
                Target lesson identifier.

        Processing:
            1. Locate owning curriculum and lesson under learner ownership.
            2. Load learner context and assemble bounded `LessonContextBundle`.

        Output:
            LessonContextBundle:
                Bounded teaching context for future Module 10/15 teachers.

        Edge Cases Considered:
            - Raises ResourceNotFoundError when lesson is missing or unauthorized.
        """
        found = await self._c_repo.find_lesson_and_curriculum(learner_id, lesson_id)
        if found is None:
            raise ResourceNotFoundError(message="Lesson not found.")
        curr, lesson = found
        m2_ctx = await self._load_learner_context(learner_id, curr.goal_id)
        curr_ctx = await build_learner_curriculum_context(m2_ctx, [], self._mastery_provider)
        return build_lesson_context_bundle(curr, lesson, curr_ctx)

    async def revise_learning_path(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        request: LearningPathReviseRequest,
    ) -> tuple[Curriculum, CurriculumChangeSet]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.
            request (LearningPathReviseRequest):
                Incremental graph or preference change descriptor.

        Processing:
            1. Load active curriculum for `(learner_id, goal_id)`.
            2. Compute revised curriculum version and `CurriculumChangeSet`.
            3. Persist both atomically.

        Output:
            tuple[Curriculum, CurriculumChangeSet]:
                Revised active curriculum and change record.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if no active curriculum exists yet.
        """
        current = await self.get_active_curriculum(learner_id, goal_id)
        revised, change_set = revise_curriculum_incrementally(current, request)
        await self._c_repo.persist_curriculum(revised, change_set)
        return revised, change_set

    async def update_learning_pace(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        request: LearningPaceUpdateRequest,
    ) -> PaceDecision:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.
            request (LearningPaceUpdateRequest):
                Observed session signals or explicit learner pace requests.

        Processing:
            1. Load learner context to verify goal ownership.
            2. Build `LearningPaceContext` and evaluate adaptive `PaceDecision`.
            3. Persist pacing state.

        Output:
            PaceDecision:
                Explainable pacing recommendation.

        Edge Cases Considered:
            - Defaults missing durations to `config.default_lesson_minutes`.
        """
        m2_ctx = await self._load_learner_context(learner_id, goal_id)
        default_mins = float(self._config.default_lesson_minutes)
        pace_ctx = LearningPaceContext(
            learner_id=learner_id,
            goal_id=goal_id,
            current_speaking_pace=request.speaking_pace or m2_ctx.speaking_pace,
            current_assistance_level=AssistanceLevel.STEP_BY_STEP_GUIDANCE,
            expected_duration_minutes=request.expected_duration_minutes or default_mins,
            actual_duration_minutes=request.actual_duration_minutes or default_mins,
            mistake_count=request.mistake_count,
            mastery_confidence=request.mastery_confidence,
            requested_slower=request.requested_slower,
            requested_faster=request.requested_faster,
            connectivity_preference=m2_ctx.connectivity_preference,
        )
        decision = evaluate_adaptive_pace(pace_ctx, self._config)
        await self._c_repo.upsert_pace_state(learner_id, goal_id, decision)
        return decision

    async def get_coverage(
        self,
        learner_id: uuid.UUID,
        curriculum_id: str,
    ) -> CoverageReport:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            curriculum_id (str):
                Target curriculum identifier.

        Processing:
            1. Load curriculum verifying ownership and return its `CoverageReport`.

        Output:
            CoverageReport:
                Coverage summary and identified gaps.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if absent or unauthorized.
        """
        curr = await self._c_repo.get_curriculum_by_id(learner_id, curriculum_id)
        if curr is None:
            raise ResourceNotFoundError(message="Curriculum not found.")
        return curr.coverage_report

    async def get_versions(
        self,
        learner_id: uuid.UUID,
        curriculum_id: str,
    ) -> list[Curriculum]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            curriculum_id (str):
                Target curriculum identifier.

        Processing:
            1. Verify caller owns `curriculum_id`.
            2. Return all version records for its owning `goal_id`.

        Output:
            list[Curriculum]:
                Version history ordered newest-first.

        Edge Cases Considered:
            - Raises ResourceNotFoundError if absent or unauthorized.
        """
        curr = await self._c_repo.get_curriculum_by_id(learner_id, curriculum_id)
        if curr is None:
            raise ResourceNotFoundError(message="Curriculum not found.")
        return await self._c_repo.list_versions_for_goal(learner_id, curr.goal_id)
