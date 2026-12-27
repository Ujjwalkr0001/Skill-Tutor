"""Thread-safe versioned cache for validated generalized perception & verification plans."""

from __future__ import annotations

import threading

from backend.app.modules.m09_skill_generalization.schemas import GeneralizedPlanBundle


class GeneralizedPlanCache:
    """Caches validated plan bundles and invalidates strictly on version drift."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe dict keyed by `(learner_id, skill_id, task_id, step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - Deep-copies entries on read/write to avoid cross-request mutation.
        """
        self._lock = threading.Lock()
        self._bundles: dict[tuple[str, str, str, str], GeneralizedPlanBundle] = {}

    def put(self, learner_id: str, bundle: GeneralizedPlanBundle) -> None:
        """
        Input:
            learner_id (str): Owning learner identifier for tenant isolation.
            bundle (GeneralizedPlanBundle): Validated plan bundle to store.

        Processing:
            1. Store deep copy under `(learner_id, skill_id, task_id, step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - Keeps learners strictly isolated in cache keys.
        """
        key = (learner_id, bundle.skill_id, bundle.task_id, bundle.step_id)
        with self._lock:
            self._bundles[key] = bundle.model_copy(deep=True)

    def get(
        self,
        learner_id: str,
        skill_id: str,
        task_id: str,
        step_id: str,
        expected_state_version: int = 1,
        source_evidence_version: int = 1,
        tool_registry_version: str = "1.0.0",
    ) -> GeneralizedPlanBundle | None:
        """
        Input:
            learner_id (str): Owning learner ID.
            skill_id (str): Skill ID.
            task_id (str): Task ID.
            step_id (str): Step ID.
            expected_state_version (int): Active ExpectedState version.
            source_evidence_version (int): Active resource evidence version.
            tool_registry_version (str): Active tool registry version.

        Processing:
            1. Fetch cached bundle.
            2. Invalidate and return None if any version differs.

        Output:
            GeneralizedPlanBundle | None: Fresh valid bundle or None on miss/stale.

        Edge Cases Considered:
            - Guarantees stale plans are never reused after registry or resource updates.
        """
        key = (learner_id, skill_id, task_id, step_id)
        with self._lock:
            bundle = self._bundles.get(key)
            if bundle is None:
                return None
            if (
                bundle.expected_state_version != expected_state_version
                or bundle.source_evidence_version != source_evidence_version
                or bundle.tool_registry_version != tool_registry_version
            ):
                del self._bundles[key]
                return None
            return bundle.model_copy(deep=True)

    def invalidate_skill(self, learner_id: str, skill_id: str) -> int:
        """
        Input:
            learner_id (str): Owning learner ID.
            skill_id (str): Skill whose cached plans should be cleared.

        Processing:
            1. Remove all entries matching `(learner_id, skill_id)`.

        Output:
            int: Number of invalidated cache entries.

        Edge Cases Considered:
            - Safe no-op returning `0` when no entries exist.
        """
        with self._lock:
            to_del = [k for k in self._bundles if k[0] == learner_id and k[1] == skill_id]
            for k in to_del:
                del self._bundles[k]
            return len(to_del)
