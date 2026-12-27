"""Learner-scoped versioned repository for Module 11 PersonalizedCurriculumPlan records."""

from __future__ import annotations

import threading

from backend.app.modules.m11_curriculum_planning.schemas import PersonalizedCurriculumPlan


class CurriculumRepository:
    """Stores versioned curriculum plans with strict learner ownership isolation."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe storage keyed by `curriculum_id`.

        Output:
            None.

        Edge Cases Considered:
            - Deep-copies entries on read/write to prevent accidental mutation.
        """
        self._lock = threading.Lock()
        self._plans: dict[str, PersonalizedCurriculumPlan] = {}

    def save(self, plan: PersonalizedCurriculumPlan) -> None:
        """
        Input:
            plan (PersonalizedCurriculumPlan): Validated curriculum plan to persist.

        Processing:
            1. Store deep copy under `plan.curriculum_id`.

        Output:
            None.

        Edge Cases Considered:
            - Safe upsert for incremental version updates.
        """
        with self._lock:
            self._plans[plan.curriculum_id] = plan.model_copy(deep=True)

    def get_for_learner(
        self,
        curriculum_id: str,
        learner_id: str,
    ) -> PersonalizedCurriculumPlan | None:
        """
        Input:
            curriculum_id (str): Curriculum identifier.
            learner_id (str): Requesting authenticated learner identifier.

        Processing:
            1. Fetch plan and enforce `plan.learner_id == learner_id`.

        Output:
            PersonalizedCurriculumPlan | None: Plan if owned by learner, else `None`.

        Edge Cases Considered:
            - Cross-learner reads return `None` strictly.
        """
        with self._lock:
            plan = self._plans.get(curriculum_id)
            if plan is None or plan.learner_id != learner_id:
                return None
            return plan.model_copy(deep=True)
