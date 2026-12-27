"""Session-scoped temporal OCR region cache with strict invalidation and memory bounds."""

from __future__ import annotations

import threading
import time

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionState


def _boxes_overlap(a: BoundingBox, b: BoundingBox) -> bool:
    """
    Input:
        a (BoundingBox):
            First axis-aligned bounding box.
        b (BoundingBox):
            Second axis-aligned bounding box.

    Processing:
        1. Test separating-axis condition on X and Y spans.

    Output:
        bool:
            True when the rectangles overlap or touch.

    Edge Cases Considered:
        - Degenerate touching edges count as overlapping for safe cache invalidation.
    """
    return not (a.x2 < b.x1 or b.x2 < a.x1 or a.y2 < b.y1 or b.y2 < a.y1)


class SessionOCRCache:
    """Isolated per-session OCR region cache supporting hash reuse and partial invalidation."""

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Cache TTL, refresh interval, and per-session region cap.

        Processing:
            1. Initialize thread-safe per-session stores and telemetry counters.

        Output:
            None.

        Edge Cases Considered:
            - Strictly isolates private screen content across learner sessions.
        """
        self._config = config
        self._lock = threading.Lock()
        self._regions: dict[str, dict[str, OCRRegionState]] = {}
        self._source_meta: dict[str, tuple[str, int]] = {}
        self._last_full_refresh: dict[str, float] = {}
        self.hits: int = 0
        self.misses: int = 0

    def _ensure_source_generation(self, session_id: str, source_id: str, generation: int) -> None:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Monotonic source-generation number.

        Processing:
            1. If `source_id` or `generation` changed from stored value, clear all
               cached regions for that session immediately.

        Output:
            None.

        Edge Cases Considered:
            - Prevents stale PowerPoint OCR from surviving a switch to another window/camera.
        """
        prev = self._source_meta.get(session_id)
        if prev != (source_id, generation):
            self._regions[session_id] = {}
            self._source_meta[session_id] = (source_id, generation)
            self._last_full_refresh.pop(session_id, None)

    def needs_full_refresh(
        self,
        session_id: str,
        source_id: str,
        generation: int,
        now_s: float | None = None,
    ) -> bool:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Validate source generation.
            2. Return True if no full refresh has run yet or if elapsed time exceeds
               `periodic_full_refresh_seconds`.

        Output:
            bool:
                True when a periodic full-frame refresh is required.

        Edge Cases Considered:
            - Prevents silent drift from long sequences of incremental partial updates.
        """
        ts = time.time() if now_s is None else now_s
        with self._lock:
            self._ensure_source_generation(session_id, source_id, generation)
            last = self._last_full_refresh.get(session_id)
            return last is None or (ts - last) >= self._config.periodic_full_refresh_seconds

    def invalidate_all(self, session_id: str, source_id: str, generation: int) -> None:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.

        Processing:
            1. Remove all cached regions for `session_id` and record active source meta.

        Output:
            None.

        Edge Cases Considered:
            - Safe on empty or unseen sessions.
        """
        with self._lock:
            self._regions[session_id] = {}
            self._source_meta[session_id] = (source_id, generation)
            self._last_full_refresh.pop(session_id, None)

    def invalidate_regions(self, session_id: str, changed_boxes: list[BoundingBox]) -> int:
        """
        Input:
            session_id (str):
                Learner session identifier.
            changed_boxes (list[BoundingBox]):
                Regions modified since previous frame.

        Processing:
            1. Delete every cached region overlapping any box in `changed_boxes`.

        Output:
            int:
                Number of invalidated cached regions.

        Edge Cases Considered:
            - Ensures deleted text never persists as stale state after a partial screen edit.
        """
        if not changed_boxes:
            return 0
        with self._lock:
            store = self._regions.get(session_id, {})
            to_delete = [
                rid
                for rid, state in store.items()
                if any(_boxes_overlap(state.region_bbox, box) for box in changed_boxes)
            ]
            for rid in to_delete:
                store.pop(rid, None)
            return len(to_delete)

    def replace_all(
        self,
        session_id: str,
        source_id: str,
        generation: int,
        regions: list[OCRRegionState],
        now_s: float | None = None,
    ) -> None:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.
            regions (list[OCRRegionState]):
                Fresh full-frame OCR region states.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Replace session cache with bounded subset of `regions`.
            2. Update `_last_full_refresh` timestamp.

        Output:
            None.

        Edge Cases Considered:
            - Enforces `cache_max_regions_per_session` cap to bound memory usage.
        """
        ts = time.time() if now_s is None else now_s
        cap = self._config.cache_max_regions_per_session
        with self._lock:
            self._source_meta[session_id] = (source_id, generation)
            self._regions[session_id] = {r.region_id: r for r in regions[:cap]}
            self._last_full_refresh[session_id] = ts

    def upsert_regions(
        self,
        session_id: str,
        source_id: str,
        generation: int,
        regions: list[OCRRegionState],
    ) -> None:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.
            regions (list[OCRRegionState]):
                Newly recognized changed-region states.

        Processing:
            1. Validate source generation.
            2. Insert updated entries and evict oldest entries if memory cap is exceeded.

        Output:
            None.

        Edge Cases Considered:
            - Preserves valid entries from unchanged areas of the frame.
        """
        cap = self._config.cache_max_regions_per_session
        with self._lock:
            self._ensure_source_generation(session_id, source_id, generation)
            store = self._regions.setdefault(session_id, {})
            for r in regions:
                store[r.region_id] = r
            if len(store) > cap:
                ordered = sorted(store.values(), key=lambda item: item.last_updated_at)
                for old in ordered[: len(store) - cap]:
                    store.pop(old.region_id, None)

    def get_valid_regions(
        self,
        session_id: str,
        source_id: str,
        generation: int,
        now_s: float | None = None,
    ) -> list[OCRRegionState]:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Validate source generation matches.
            2. Filter out entries whose age exceeds `cache_ttl_seconds`.
            3. Return remaining regions sorted in top-to-bottom reading order.

        Output:
            list[OCRRegionState]:
                Fresh, non-expired cached OCR regions.

        Edge Cases Considered:
            - Never exposes expired regions as valid observations.
        """
        ts = time.time() if now_s is None else now_s
        with self._lock:
            self._ensure_source_generation(session_id, source_id, generation)
            store = self._regions.get(session_id, {})
            valid = [
                r.model_copy(update={"is_stale": False})
                for r in store.values()
                if (ts - r.last_verified_at) <= self._config.cache_ttl_seconds
            ]
            return sorted(valid, key=lambda r: (r.region_bbox.y1, r.region_bbox.x1))

    def lookup_by_hash(
        self,
        session_id: str,
        source_id: str,
        generation: int,
        region_hash: str,
    ) -> OCRRegionState | None:
        """
        Input:
            session_id (str):
                Learner session identifier.
            source_id (str):
                Active media source identifier.
            generation (int):
                Active source generation.
            region_hash (str):
                16-character region visual content hash.

        Processing:
            1. Search current source generation's cache for matching `region_hash`.
            2. Increment hit/miss counters honestly.

        Output:
            OCRRegionState | None:
                Matching region state if present, else None.

        Edge Cases Considered:
            - Empty hash always records a miss and returns None.
        """
        if not region_hash:
            self.misses += 1
            return None
        with self._lock:
            self._ensure_source_generation(session_id, source_id, generation)
            for item in self._regions.get(session_id, {}).values():
                if item.region_hash == region_hash:
                    self.hits += 1
                    return item.model_copy()
            self.misses += 1
            return None

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Learner session identifier being terminated.

        Processing:
            1. Purge all cached screen/camera text and metadata for the session.

        Output:
            None.

        Edge Cases Considered:
            - Satisfies privacy requirement to drop session content immediately on end-call.
        """
        with self._lock:
            self._regions.pop(session_id, None)
            self._source_meta.pop(session_id, None)
            self._last_full_refresh.pop(session_id, None)

    def stats(self) -> dict[str, int | float]:
        """
        Input:
            None.

        Processing:
            1. Calculate aggregate hit rate across all cache lookups.

        Output:
            dict[str, int | float]:
                Cache telemetry (`hits`, `misses`, `hit_rate`, `active_sessions`).

        Edge Cases Considered:
            - Returns `hit_rate=0.0` before any lookups occur.
        """
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "hit_rate": round(self.hits / float(total), 3) if total else 0.0,
            "active_sessions": len(self._regions),
        }
