"""Async SQLAlchemy repository for Module 07 versioned curricula and pace state."""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m07_curriculum.models import (
    CurriculumChangeSetRecord,
    CurriculumRecord,
    LearnerPaceStateRecord,
    LearningModuleRecord,
    LessonRecord,
    PracticalTaskRecord,
)
from backend.app.modules.m07_curriculum.schemas import (
    Curriculum,
    CurriculumChangeSet,
    LearningModule,
    Lesson,
    PaceDecision,
    PracticalTask,
)


class CurriculumRepository:
    """Data-access layer strictly scoping all curriculum records by learner and goal."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.

        Processing:
            1. Store session reference.

        Output:
            None: Initializes CurriculumRepository.

        Edge Cases Considered:
            - Compatible with both Neon PostgreSQL and SQLite async test sessions.
        """
        self._session = session

    async def persist_curriculum(
        self,
        curriculum: Curriculum,
        change_set: CurriculumChangeSet | None = None,
    ) -> None:
        """
        Input:
            curriculum (Curriculum):
                Newly generated or revised curriculum aggregate to persist.
            change_set (CurriculumChangeSet | None):
                Optional revision event logged alongside the new version.

        Processing:
            1. Mark any existing ACTIVE curriculum for `(learner_id, goal_id)` as SUPERSEDED.
            2. Insert `CurriculumRecord`, flush, then insert `LearningModuleRecord`s,
               flush, then insert `LessonRecord`s, flush, then `PracticalTaskRecord`s.
            3. Optionally insert `CurriculumChangeSetRecord` and commit atomically.

        Output:
            None: Persists full versioned hierarchy; rolls back on error.

        Edge Cases Considered:
            - Strict parent-before-child flush ordering prevents PostgreSQL FK violations.
            - Assigns fresh DB-unique primary keys for revised versions sharing child IDs.
        """
        try:
            await self._session.execute(
                update(CurriculumRecord)
                .where(
                    CurriculumRecord.learner_id == curriculum.learner_id,
                    CurriculumRecord.goal_id == curriculum.goal_id,
                    CurriculumRecord.status == "ACTIVE",
                )
                .values(status="SUPERSEDED")
            )
            self._session.add(
                CurriculumRecord(
                    curriculum_id=curriculum.curriculum_id,
                    learner_id=curriculum.learner_id,
                    goal_id=curriculum.goal_id,
                    title=curriculum.title,
                    skill_name=curriculum.skill_name,
                    version=curriculum.version,
                    status=curriculum.status.value,
                    source_graph_version=curriculum.source_graph_version,
                    total_estimated_minutes=curriculum.total_estimated_minutes,
                    payload=curriculum.model_dump(mode="json"),
                    processing_version=curriculum.processing_version,
                )
            )
            await self._session.flush()

            for mod in curriculum.modules:
                db_mod_id = f"{mod.module_id}_v{curriculum.version}"
                self._session.add(
                    LearningModuleRecord(
                        module_id=db_mod_id,
                        curriculum_id=curriculum.curriculum_id,
                        learner_id=curriculum.learner_id,
                        goal_id=curriculum.goal_id,
                        sequence_order=mod.sequence_order,
                        title=mod.title,
                        difficulty=mod.difficulty.value,
                        estimated_minutes=mod.estimated_minutes,
                        payload=mod.model_dump(mode="json"),
                    )
                )
            await self._session.flush()

            for mod in curriculum.modules:
                db_mod_id = f"{mod.module_id}_v{curriculum.version}"
                for les in mod.lessons:
                    db_les_id = f"{les.lesson_id}_v{curriculum.version}"
                    self._session.add(
                        LessonRecord(
                            lesson_id=db_les_id,
                            module_id=db_mod_id,
                            curriculum_id=curriculum.curriculum_id,
                            learner_id=curriculum.learner_id,
                            goal_id=curriculum.goal_id,
                            sequence_order=les.sequence_order,
                            title=les.title,
                            lesson_type=les.lesson_type.value,
                            estimated_minutes=les.estimated_minutes,
                            payload=les.model_dump(mode="json"),
                        )
                    )
            await self._session.flush()

            for mod in curriculum.modules:
                for les in mod.lessons:
                    db_les_id = f"{les.lesson_id}_v{curriculum.version}"
                    for tsk in les.tasks:
                        db_tsk_id = f"{tsk.task_id}_v{curriculum.version}"
                        self._session.add(
                            PracticalTaskRecord(
                                task_id=db_tsk_id,
                                lesson_id=db_les_id,
                                learner_id=curriculum.learner_id,
                                goal_id=curriculum.goal_id,
                                title=tsk.title,
                                estimated_minutes=tsk.estimated_minutes,
                                payload=tsk.model_dump(mode="json"),
                            )
                        )

            if change_set is not None:
                self._session.add(
                    CurriculumChangeSetRecord(
                        curriculum_change_set_id=change_set.curriculum_change_set_id,
                        curriculum_id=change_set.curriculum_id,
                        learner_id=change_set.learner_id,
                        goal_id=change_set.goal_id,
                        previous_version=change_set.previous_version,
                        new_version=change_set.new_version,
                        reason=change_set.reason.value,
                        payload=change_set.model_dump(mode="json"),
                    )
                )
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            raise

    async def get_active_curriculum(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> Curriculum | None:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Query latest `ACTIVE` curriculum matching `(learner_id, goal_id)`.

        Output:
            Curriculum | None:
                Active Curriculum model or None.

        Edge Cases Considered:
            - Strictly filters by `learner_id` to prevent cross-learner leakage.
        """
        stmt = (
            select(CurriculumRecord)
            .where(
                CurriculumRecord.learner_id == learner_id,
                CurriculumRecord.goal_id == goal_id,
                CurriculumRecord.status == "ACTIVE",
            )
            .order_by(CurriculumRecord.version.desc())
            .limit(1)
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return Curriculum.model_validate(row.payload) if row else None

    async def get_curriculum_by_id(
        self,
        learner_id: uuid.UUID,
        curriculum_id: str,
    ) -> Curriculum | None:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            curriculum_id (str):
                Curriculum identifier.

        Processing:
            1. Load curriculum row filtered by ID and `learner_id`.

        Output:
            Curriculum | None:
                Matching Curriculum or None.

        Edge Cases Considered:
            - Returns None for unknown IDs or other learners' curricula.
        """
        stmt = select(CurriculumRecord).where(
            CurriculumRecord.curriculum_id == curriculum_id,
            CurriculumRecord.learner_id == learner_id,
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return Curriculum.model_validate(row.payload) if row else None

    async def list_versions_for_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> list[Curriculum]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Select all versions for `(learner_id, goal_id)` ordered descending by version.

        Output:
            list[Curriculum]:
                Version history list.

        Edge Cases Considered:
            - Returns `[]` when no curriculum exists yet.
        """
        stmt = (
            select(CurriculumRecord)
            .where(
                CurriculumRecord.learner_id == learner_id,
                CurriculumRecord.goal_id == goal_id,
            )
            .order_by(CurriculumRecord.version.desc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [Curriculum.model_validate(r.payload) for r in rows]

    async def list_modules(
        self,
        learner_id: uuid.UUID,
        curriculum_id: str,
    ) -> list[LearningModule]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            curriculum_id (str):
                Parent curriculum identifier.

        Processing:
            1. Query `learning_modules` ordered by `sequence_order` scoped by `learner_id`.

        Output:
            list[LearningModule]:
                Ordered learning modules.

        Edge Cases Considered:
            - Returns `[]` for unauthorized or nonexistent curriculum IDs.
        """
        stmt = (
            select(LearningModuleRecord)
            .where(
                LearningModuleRecord.curriculum_id == curriculum_id,
                LearningModuleRecord.learner_id == learner_id,
            )
            .order_by(LearningModuleRecord.sequence_order.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [LearningModule.model_validate(r.payload) for r in rows]

    async def find_lessons_for_module(
        self,
        learner_id: uuid.UUID,
        module_id: str,
    ) -> list[Lesson]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            module_id (str):
                Logical module identifier (`mod_...` or versioned DB ID).

        Processing:
            1. Locate active/latest curriculum owned by `learner_id` containing `module_id`.
            2. Return that module's ordered lessons.

        Output:
            list[Lesson]:
                Ordered lessons in the requested module.

        Edge Cases Considered:
            - Matches both logical `mod_...` and versioned `mod_..._vN` identifiers.
        """
        stmt = (
            select(CurriculumRecord)
            .where(CurriculumRecord.learner_id == learner_id)
            .order_by(CurriculumRecord.version.desc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        for row in rows:
            curr = Curriculum.model_validate(row.payload)
            for mod in curr.modules:
                if mod.module_id == module_id or f"{mod.module_id}_v{curr.version}" == module_id:
                    return mod.lessons
        return []

    async def find_lesson_and_curriculum(
        self,
        learner_id: uuid.UUID,
        lesson_id: str,
    ) -> tuple[Curriculum, Lesson] | None:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            lesson_id (str):
                Logical or versioned lesson identifier.

        Processing:
            1. Scan learner-owned curricula newest-first to locate matching lesson.

        Output:
            tuple[Curriculum, Lesson] | None:
                Owning curriculum and lesson, or None if not found.

        Edge Cases Considered:
            - Enforces learner ownership strictly.
        """
        stmt = (
            select(CurriculumRecord)
            .where(CurriculumRecord.learner_id == learner_id)
            .order_by(CurriculumRecord.version.desc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        for row in rows:
            curr = Curriculum.model_validate(row.payload)
            for mod in curr.modules:
                for les in mod.lessons:
                    if (
                        les.lesson_id == lesson_id
                        or f"{les.lesson_id}_v{curr.version}" == lesson_id
                    ):
                        return curr, les
        return None

    async def find_tasks_for_lesson(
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
            1. Resolve owning lesson via `find_lesson_and_curriculum()`.
            2. Return its task list or `[]`.

        Output:
            list[PracticalTask]:
                Practical tasks attached to the lesson.

        Edge Cases Considered:
            - Returns `[]` cleanly if lesson is absent or belongs to another learner.
        """
        found = await self.find_lesson_and_curriculum(learner_id, lesson_id)
        return found[1].tasks if found else []

    async def upsert_pace_state(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        decision: PaceDecision,
    ) -> None:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.
            decision (PaceDecision):
                Adaptive pacing decision to persist.

        Processing:
            1. Upsert `LearnerPaceStateRecord` keyed by deterministic `(learner_id, goal_id)`.

        Output:
            None: Commits updated pacing state.

        Edge Cases Considered:
            - Creates row if absent; updates in place if already present.
        """
        state_id = f"pace_{learner_id.hex[:8]}_{goal_id.hex[:8]}"
        existing = await self._session.get(LearnerPaceStateRecord, state_id)
        rationale_text = " | ".join(decision.rationale)
        if existing is None:
            self._session.add(
                LearnerPaceStateRecord(
                    pace_state_id=state_id,
                    learner_id=learner_id,
                    goal_id=goal_id,
                    speaking_pace=decision.recommended_speaking_pace.value,
                    assistance_level=decision.recommended_assistance_level.value,
                    recommended_lesson_minutes=decision.recommended_lesson_minutes,
                    insert_remediation=decision.insert_remediation,
                    rationale=rationale_text,
                )
            )
        else:
            existing.speaking_pace = decision.recommended_speaking_pace.value
            existing.assistance_level = decision.recommended_assistance_level.value
            existing.recommended_lesson_minutes = decision.recommended_lesson_minutes
            existing.insert_remediation = decision.insert_remediation
            existing.rationale = rationale_text
        await self._session.commit()
