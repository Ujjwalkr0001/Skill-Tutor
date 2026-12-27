"""Freshness-aware observed state aggregation with strict stale-result rejection."""

from __future__ import annotations

import threading
import time

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import FreshnessStatus
from backend.app.modules.m07_9_perception.schemas import (
    AggregatedObservedState,
    FreshObservation,
    OCRRegionState,
)


class FreshnessManager:
    """Evaluates whether an observation is fresh, verified-cached, or stale."""

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Freshness window policy (`observation_fresh_window_ms`).

        Processing:
            1. Store configuration reference.

        Output:
            None.

        Edge Cases Considered:
            - Converts millisecond window safely to seconds for timestamp comparisons.
        """
        self._fresh_window_s = config.observation_fresh_window_ms / 1000.0

    def classify(
        self,
        observation: FreshObservation,
        now_s: float | None = None,
    ) -> FreshnessStatus:
        """
        Input:
            observation (FreshObservation):
                Candidate observation bearing `captured_at` and current status.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Preserve explicit terminal states (`UNAVAILABLE`, `REJECTED_OUTDATED`,
               `CONFLICTING`).
            2. Compare age `now - captured_at` against `_fresh_window_s`.

        Output:
            FreshnessStatus:
                Effective freshness classification.

        Edge Cases Considered:
            - Never promotes an `UNAVAILABLE` observation to `FRESH`.
        """
        if observation.freshness_status in (
            FreshnessStatus.UNAVAILABLE,
            FreshnessStatus.REJECTED_OUTDATED,
            FreshnessStatus.CONFLICTING,
        ):
            return observation.freshness_status
        ts = time.time() if now_s is None else now_s
        if (ts - observation.captured_at) > self._fresh_window_s:
            return FreshnessStatus.STALE
        return observation.freshness_status


class ObservedStateAggregator:
    """Merges asynchronous partial observations while rejecting outdated results."""

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Freshness policy settings.

        Processing:
            1. Initialize thread-safe per-session state map and freshness evaluator.

        Output:
            None.

        Edge Cases Considered:
            - Strictly isolates session observations across learners.
        """
        self._freshness = FreshnessManager(config)
        self._lock = threading.Lock()
        self._states: dict[str, AggregatedObservedState] = {}
        self._last_seq: dict[str, int] = {}

    def apply_observation(
        self,
        observation: FreshObservation,
        regions: list[OCRRegionState] | None = None,
        now_s: float | None = None,
    ) -> tuple[AggregatedObservedState, bool]:
        """
        Input:
            observation (FreshObservation):
                Incoming asynchronous partial observation.
            regions (list[OCRRegionState] | None):
                Optional active OCR region states accompanying an OCR observation.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. If `source_id` or `source_generation` advanced, reset state immediately so
               previous app observations never leak into the new source.
            2. Reject outdated observations whose `source_generation` is lower than active
               or whose `sequence_number` is older than the latest accepted observation.
            3. Merge compatible features, update independent feature freshness, and flag
               unavailable capabilities explicitly.
            4. Never copy `ExpectedState` into `ObservedState`.

        Output:
            tuple[AggregatedObservedState, bool]:
                `(updated_state, accepted)` where `accepted=False` means rejected as stale.

        Edge Cases Considered:
            - Out-of-order delayed OCR results cannot overwrite newer valid state.
            - Source switching invalidates all prior source features cleanly.
        """
        sid = observation.session_id
        status = self._freshness.classify(observation, now_s=now_s)
        ts = time.time() if now_s is None else now_s

        with self._lock:
            curr = self._states.get(sid)
            if curr is None:
                curr = AggregatedObservedState(
                    session_id=sid,
                    source_id=observation.source_id,
                    source_generation=observation.source_generation,
                )
                self._states[sid] = curr
                self._last_seq[sid] = -1

            # Reject observations from an older source generation
            if observation.source_generation < curr.source_generation:
                curr.rejected_stale_count += 1
                return curr.model_copy(deep=True), False

            # Source switch or newer generation: invalidate prior state completely
            if (
                observation.source_generation > curr.source_generation
                or observation.source_id != curr.source_id
            ):
                curr = AggregatedObservedState(
                    session_id=sid,
                    source_id=observation.source_id,
                    source_generation=observation.source_generation,
                )
                self._states[sid] = curr
                self._last_seq[sid] = -1

            # Reject delayed out-of-order sequence from same generation
            if observation.sequence_number < self._last_seq[sid]:
                curr.rejected_stale_count += 1
                return curr.model_copy(deep=True), False

            self._last_seq[sid] = observation.sequence_number
            curr.latest_frame_id = observation.frame_id
            curr.updated_at = ts

            obs_key = observation.observation_type.value
            curr.feature_freshness[obs_key] = status

            if status == FreshnessStatus.UNAVAILABLE:
                if obs_key not in curr.unavailable_capabilities:
                    curr.unavailable_capabilities.append(obs_key)
                curr.verification_evidence_available = False
                return curr.model_copy(deep=True), True

            if obs_key in curr.unavailable_capabilities:
                curr.unavailable_capabilities.remove(obs_key)

            curr.observed_features.update(observation.observed_features)
            for ref in observation.evidence_references:
                if ref not in curr.evidence_references:
                    curr.evidence_references.append(ref)
            curr.evidence_references = curr.evidence_references[-25:]

            if regions is not None:
                curr.regions = list(regions)
                curr.visible_text = [r.recognized_text for r in regions]
            elif "visible_text" in observation.observed_features:
                curr.visible_text = list(observation.observed_features["visible_text"])

            curr.verification_evidence_available = bool(
                curr.visible_text or curr.observed_features.get("object_state")
            )
            return curr.model_copy(deep=True), True

    def get_state(self, session_id: str) -> AggregatedObservedState | None:
        """
        Input:
            session_id (str):
                Learner session identifier.

        Processing:
            1. Return a deep copy of current aggregated state if present.

        Output:
            AggregatedObservedState | None:
                Current session state or None if unseen.

        Edge Cases Considered:
            - Returns a copy so callers cannot mutate shared internal state.
        """
        with self._lock:
            curr = self._states.get(session_id)
            return curr.model_copy(deep=True) if curr is not None else None

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Terminated session identifier.

        Processing:
            1. Purge aggregated state and sequence watermark for the session.

        Output:
            None.

        Edge Cases Considered:
            - Safe on missing session IDs.
        """
        with self._lock:
            self._states.pop(session_id, None)
            self._last_seq.pop(session_id, None)
