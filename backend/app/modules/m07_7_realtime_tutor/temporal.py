"""Temporal context ring buffers, state stabilizer (hysteresis), and transition detector."""

from __future__ import annotations

from collections import deque
from typing import Any

from backend.app.modules.m07_7_realtime_tutor.schemas import (
    StateTransition,
    UniversalObservedState,
    VisualFrame,
)


class StateStabilizer:
    """Debounces flickering semantic observations via confidence-aware temporal voting."""

    def __init__(
        self,
        required_consistent_hits: int = 2,
        fast_accept_confidence: float = 0.85,
    ) -> None:
        """
        Input:
            required_consistent_hits (int):
                Consecutive/recent matches required before promoting an ambiguous state.
            fast_accept_confidence (float):
                High-confidence threshold allowing immediate acceptance of unambiguous changes.

        Processing:
            1. Store stabilization thresholds and initialize per-session observation buffers.

        Output:
            None: Initializes StateStabilizer.

        Edge Cases Considered:
            - Accepts crisp unambiguous transitions immediately while debouncing jitter.
        """
        self._required_hits = max(1, required_consistent_hits)
        self._fast_conf = fast_accept_confidence
        self._history: dict[str, deque[UniversalObservedState]] = {}
        self._stable: dict[str, UniversalObservedState] = {}

    def update(self, obs: UniversalObservedState) -> tuple[UniversalObservedState | None, bool]:
        """
        Input:
            obs (UniversalObservedState):
                Latest semantic observation produced by Layer 2 perception.

        Processing:
            1. Reject out-of-order observations older than the current stable timestamp.
            2. Append `obs` to the bounded history buffer.
            3. Promote immediately if first observation or `observation_confidence >= fast_conf`.
            4. Otherwise promote only when `required_consistent_hits` recent observations
               share the same `semantic_attributes` signature.

        Output:
            tuple[UniversalObservedState | None, bool]:
                `(current_stable_state, state_changed_flag)`.

        Edge Cases Considered:
            - Out-of-order observations are ignored without regressing current stable state.
        """
        sid = obs.session_id
        current = self._stable.get(sid)
        if current is not None and obs.observed_at < current.observed_at:
            return current, False

        hist = self._history.setdefault(sid, deque(maxlen=max(4, self._required_hits + 2)))
        hist.append(obs)

        if current is None:
            self._stable[sid] = obs
            return obs, True

        if obs.semantic_attributes == current.semantic_attributes and (
            obs.application_context == current.application_context
        ):
            self._stable[sid] = obs
            return obs, False

        if obs.observation_confidence >= self._fast_conf:
            self._stable[sid] = obs
            return obs, True

        matches = sum(
            1
            for item in hist
            if item.semantic_attributes == obs.semantic_attributes
            and item.application_context == obs.application_context
        )
        if matches >= self._required_hits:
            self._stable[sid] = obs
            return obs, True

        return current, False


class StateTransitionDetector:
    """Compares previous and current stabilized states to emit semantic StateTransitions."""

    def detect(
        self,
        previous: UniversalObservedState | None,
        current: UniversalObservedState,
    ) -> StateTransition | None:
        """
        Input:
            previous (UniversalObservedState | None):
                Previously stabilized state, or None at session start.
            current (UniversalObservedState):
                Newly stabilized observation.

        Processing:
            1. Compute attribute diffs (`previous` vs `current`), added/removed entities,
               and application context changes.
            2. Return `None` if zero meaningful semantic differences exist.

        Output:
            StateTransition | None:
                Structured semantic transition, or None if unchanged.

        Edge Cases Considered:
            - Pure pixel noise with identical semantic attributes emits `None`.
        """
        changed_attrs: dict[str, dict[str, Any]] = {}
        prev_attrs = previous.semantic_attributes if previous else {}
        curr_attrs = current.semantic_attributes
        for key in set(prev_attrs.keys()) | set(curr_attrs.keys()):
            if prev_attrs.get(key) != curr_attrs.get(key):
                changed_attrs[key] = {
                    "previous": prev_attrs.get(key),
                    "current": curr_attrs.get(key),
                }

        prev_ents = set(previous.detected_entities) if previous else set()
        curr_ents = set(current.detected_entities)
        added = sorted(curr_ents - prev_ents)
        removed = sorted(prev_ents - curr_ents)

        ctx_changed = (
            previous is not None and previous.application_context != current.application_context
        )
        if (
            previous is not None
            and not changed_attrs
            and not added
            and not removed
            and not ctx_changed
        ):
            return None

        t_type = (
            "INITIAL_STATE_OBSERVED"
            if previous is None
            else "SEMANTIC_ATTRIBUTE_CHANGED"
            if changed_attrs
            else "ENTITY_SET_CHANGED"
            if (added or removed)
            else "APPLICATION_CONTEXT_CHANGED"
        )
        return StateTransition(
            session_id=current.session_id,
            previous_state_id=previous.observed_state_id if previous else None,
            current_state_id=current.observed_state_id,
            transition_type=t_type,
            changed_attributes=changed_attrs,
            added_entities=added,
            removed_entities=removed,
            transition_started_at=previous.observed_at if previous else current.observed_at,
            transition_detected_at=current.observed_at,
            supporting_evidence=list(current.supporting_evidence),
            confidence=current.observation_confidence,
            limitations=list(current.limitations),
        )


class TemporalContextManager:
    """Maintains bounded short-term frame, observation, and transition buffers per session."""

    def __init__(self, max_frames: int = 30, max_observations: int = 20) -> None:
        """
        Input:
            max_frames (int):
                Ring buffer cap for recent frames.
            max_observations (int):
                Ring buffer cap for recent semantic observations.

        Processing:
            1. Initialize bounded per-session dictionaries.

        Output:
            None: Initializes TemporalContextManager.

        Edge Cases Considered:
            - Prevents unbounded RAM accumulation during long tutoring sessions.
        """
        self._max_frames = max(5, max_frames)
        self._max_obs = max(5, max_observations)
        self._frames: dict[str, deque[VisualFrame]] = {}
        self._observations: dict[str, deque[UniversalObservedState]] = {}
        self._transitions: dict[str, deque[StateTransition]] = {}
        self._versions: dict[str, tuple[int, int]] = {}

    def record_frame(self, frame: VisualFrame) -> None:
        """
        Input:
            frame (VisualFrame):
                Captured visual frame metadata.

        Processing:
            1. Append frame to the session's bounded ring buffer.

        Output:
            None.

        Edge Cases Considered:
            - Oldest frame is evicted automatically once buffer reaches `max_frames`.
        """
        buf = self._frames.setdefault(frame.session_id, deque(maxlen=self._max_frames))
        buf.append(frame)

    def record_observation(self, obs: UniversalObservedState) -> None:
        """
        Input:
            obs (UniversalObservedState):
                Stabilized semantic observation.

        Processing:
            1. Append observation to the session's bounded ring buffer.

        Output:
            None.

        Edge Cases Considered:
            - Preserves strictly causal arrival history.
        """
        buf = self._observations.setdefault(obs.session_id, deque(maxlen=self._max_obs))
        buf.append(obs)

    def record_transition(self, transition: StateTransition) -> None:
        """
        Input:
            transition (StateTransition):
                Detected semantic state transition.

        Processing:
            1. Append transition to bounded history.

        Output:
            None.

        Edge Cases Considered:
            - Limits retained transition count to `max_obs`.
        """
        buf = self._transitions.setdefault(transition.session_id, deque(maxlen=self._max_obs))
        buf.append(transition)

    def invalidate_if_version_changed(
        self,
        session_id: str,
        curriculum_version: int,
        graph_version: int,
    ) -> bool:
        """
        Input:
            session_id (str):
                Target session ID.
            curriculum_version (int):
                Active curriculum version.
            graph_version (int):
                Active graph version.

        Processing:
            1. Compare against cached `(curriculum_version, graph_version)`.
            2. Clear cached observations/transitions if either version changed.

        Output:
            bool:
                True if cache was invalidated, False if versions matched.

        Edge Cases Considered:
            - Prevents stale lesson expectations from mixing with updated graphs.
        """
        new_ver = (curriculum_version, graph_version)
        prev_ver = self._versions.get(session_id)
        self._versions[session_id] = new_ver
        if prev_ver is not None and prev_ver != new_ver:
            self._observations.pop(session_id, None)
            self._transitions.pop(session_id, None)
            return True
        return False

    def recent_observations(self, session_id: str) -> list[UniversalObservedState]:
        """
        Input:
            session_id (str):
                Target session ID.

        Processing:
            1. Return a snapshot list of retained observations.

        Output:
            list[UniversalObservedState]:
                Recent observations ordered oldest to newest.

        Edge Cases Considered:
            - Returns `[]` cleanly for new sessions.
        """
        return list(self._observations.get(session_id, []))
