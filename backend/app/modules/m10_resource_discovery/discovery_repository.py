"""Learner-scoped persistence repository for Module 10 ResourceDiscoveryResult records."""

from __future__ import annotations

import threading

from backend.app.modules.m10_resource_discovery.schemas import ResourceDiscoveryResult


class DiscoveryRepository:
    """Thread-safe in-memory repository enforcing learner ownership isolation."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe dictionary storing discovery results by `discovery_id`.

        Output:
            None.

        Edge Cases Considered:
            - Deep-copies entries on save/read to prevent cross-request mutation.
        """
        self._lock = threading.Lock()
        self._items: dict[str, ResourceDiscoveryResult] = {}

    def save(self, result: ResourceDiscoveryResult) -> None:
        """
        Input:
            result (ResourceDiscoveryResult): Completed/partial discovery result to persist.

        Processing:
            1. Store deep copy indexed by `result.discovery_id`.

        Output:
            None.

        Edge Cases Considered:
            - Overwrites existing record with same ID safely.
        """
        with self._lock:
            self._items[result.discovery_id] = result.model_copy(deep=True)

    def get_for_learner(
        self,
        discovery_id: str,
        learner_id: str,
    ) -> ResourceDiscoveryResult | None:
        """
        Input:
            discovery_id (str): Stored discovery result identifier.
            learner_id (str): Requesting authenticated learner identifier.

        Processing:
            1. Fetch record and verify `result.learning_goal.learner_id == learner_id`.

        Output:
            ResourceDiscoveryResult | None: Result if owned by learner, else `None`.

        Edge Cases Considered:
            - Cross-learner reads return `None` strictly (ownership isolation).
        """
        with self._lock:
            item = self._items.get(discovery_id)
            if item is None or item.learning_goal.learner_id != learner_id:
                return None
            return item.model_copy(deep=True)
