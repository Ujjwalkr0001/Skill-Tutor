"""Causal action lifecycle management, completion detection, and intent estimation."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m07_7_realtime_tutor.enums import ActionLifecycle, LearnerIntent
from backend.app.modules.m07_7_realtime_tutor.schemas import (
    ActionCandidate,
    ActionCompletionResult,
    StateTransition,
    UniversalObservedState,
)


def detect_action_completion(
    expected_conditions: dict[str, Any],
    observed: UniversalObservedState,
    action: ActionCandidate,
    is_motion_active: bool = False,
) -> ActionCompletionResult:
    """
    Input:
        expected_conditions (dict[str, Any]):
            Required postconditions as `{attribute_name: expected_value}` pairs.
        observed (UniversalObservedState):
            Latest stabilized observation (strictly causal, timestamp `<= now`).
        action (ActionCandidate):
            Candidate action currently tracked for the learner.
        is_motion_active (bool):
            Whether Layer 1 still detects active learner motion/editing.

    Processing:
        1. Evaluate each required postcondition against `observed.semantic_attributes`.
        2. Separate satisfied conditions from missing conditions.
        3. Mark `COMPLETED` only when ALL required postconditions are satisfied
           and motion is settled; otherwise mark `IN_PROGRESS` or `COMPLETION_CANDIDATE`.

    Output:
        ActionCompletionResult:
            Evidence-backed completion flag, lifecycle state, satisfied/missing conditions.

    Edge Cases Considered:
        - Stopping motion alone does NOT mark an action completed if postconditions fail.
        - Missing observations never fabricate completion.
    """
    satisfied: list[str] = []
    missing: list[str] = []

    for attr, expected_val in expected_conditions.items():
        actual_val = observed.semantic_attributes.get(attr)
        if (
            actual_val is not None
            and str(actual_val).strip().lower() == str(expected_val).strip().lower()
        ):
            satisfied.append(f"{attr}=={expected_val}")
        else:
            missing.append(f"{attr}=={expected_val}")

    if expected_conditions and not missing:
        if is_motion_active:
            return ActionCompletionResult(
                action_id=action.action_candidate_id,
                is_completed=False,
                lifecycle=ActionLifecycle.COMPLETION_CANDIDATE,
                satisfied_conditions=satisfied,
                missing_conditions=missing,
                supporting_evidence=list(observed.supporting_evidence),
                limitations=["Postconditions visible, waiting for learner motion to settle."],
            )
        return ActionCompletionResult(
            action_id=action.action_candidate_id,
            is_completed=True,
            lifecycle=ActionLifecycle.COMPLETED,
            satisfied_conditions=satisfied,
            missing_conditions=missing,
            supporting_evidence=list(observed.supporting_evidence),
            limitations=list(observed.limitations),
        )

    lifecycle = ActionLifecycle.IN_PROGRESS if is_motion_active or satisfied else action.lifecycle
    return ActionCompletionResult(
        action_id=action.action_candidate_id,
        is_completed=False,
        lifecycle=lifecycle,
        satisfied_conditions=satisfied,
        missing_conditions=missing,
        supporting_evidence=list(observed.supporting_evidence),
        limitations=list(observed.limitations),
    )


def estimate_learner_intent(
    transition: StateTransition | None,
    expected_conditions: dict[str, Any],
    asked_question: bool = False,
    was_deviating: bool = False,
) -> LearnerIntent:
    """
    Input:
        transition (StateTransition | None):
            Latest detected semantic state transition.
        expected_conditions (dict[str, Any]):
            Target postconditions for the current step.
        asked_question (bool):
            Whether the learner explicitly asked a spoken/text question.
        was_deviating (bool):
            Whether the session previously held an active deviation.

    Processing:
        1. Prioritize explicit `ASK_FOR_HELP` when a question was asked.
        2. Infer `SELF_CORRECT` if returning to expected values from a prior deviation.
        3. Infer `PERFORM_CURRENT_STEP` if any transition moves toward expected conditions.
        4. Otherwise infer `EXPLORE_APPLICATION` or `UNKNOWN`.

    Output:
        LearnerIntent:
            Inferred candidate learner intention (never treated as certain fact).

    Edge Cases Considered:
        - Relies purely on observable behavior and explicit utterances.
    """
    if asked_question:
        return LearnerIntent.ASK_FOR_HELP
    if transition is None:
        return LearnerIntent.UNKNOWN
    for attr, expected_val in expected_conditions.items():
        diff = transition.changed_attributes.get(attr)
        if (
            diff
            and str(diff.get("current", "")).strip().lower()
            == str(expected_val).strip().lower()
        ):
            return (
                LearnerIntent.SELF_CORRECT
                if was_deviating
                else LearnerIntent.PERFORM_CURRENT_STEP
            )
    if transition.changed_attributes:
        return LearnerIntent.EXPLORE_APPLICATION
    return LearnerIntent.UNKNOWN


class ActionLifecycleManager:
    """Tracks per-session causal action progression decoupled from correctness."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize active action map.

        Output:
            None: Initializes ActionLifecycleManager.

        Edge Cases Considered:
            - Creates a fresh candidate lazily when a session starts.
        """
        self._active: dict[str, ActionCandidate] = {}

    def get_or_create(
        self,
        session_id: str,
        step_id: str,
        description: str,
        now_ts: float,
    ) -> ActionCandidate:
        """
        Input:
            session_id (str):
                Active session identifier.
            step_id (str):
                Current practical step ID.
            description (str):
                Human-readable action description.
            now_ts (float):
                Current monotonic timestamp.

        Processing:
            1. Return existing candidate if bound to `step_id`, else create a new one.

        Output:
            ActionCandidate:
                Active action candidate for the step.

        Edge Cases Considered:
            - Starts lifecycle at `NOT_STARTED`.
        """
        existing = self._active.get(session_id)
        if existing is not None and step_id in existing.related_step_ids:
            existing.last_observed_at = now_ts
            return existing
        candidate = ActionCandidate(
            session_id=session_id,
            candidate_action_type="STEP_EXECUTION",
            candidate_action_description=description,
            related_step_ids=[step_id],
            started_at=now_ts,
            last_observed_at=now_ts,
            lifecycle=ActionLifecycle.NOT_STARTED,
        )
        self._active[session_id] = candidate
        return candidate

    def update_lifecycle(self, session_id: str, lifecycle: ActionLifecycle, now_ts: float) -> None:
        """
        Input:
            session_id (str):
                Target session identifier.
            lifecycle (ActionLifecycle):
                New causal lifecycle state.
            now_ts (float):
                Current monotonic timestamp.

        Processing:
            1. Mutate active candidate lifecycle and timestamp if present.

        Output:
            None.

        Edge Cases Considered:
            - Safe no-op if session has no active candidate.
        """
        cand = self._active.get(session_id)
        if cand is not None:
            cand.lifecycle = lifecycle
            cand.last_observed_at = now_ts
