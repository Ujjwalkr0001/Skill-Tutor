"""Concurrency-safe, idempotent automatic teaching progression controller."""

from __future__ import annotations

import threading

from backend.app.modules.m07_10_visual_teaching.enums import (
    ProgressionDecision,
    VerificationStatus,
)
from backend.app.modules.m07_10_visual_teaching.schemas import (
    TeachingActionVerificationResult,
    TeachingStepSpec,
)


class AutomaticProgressionController:
    """Advances, corrects, or waits automatically without manual 'Next Step' clicks."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe session step index, completed verification IDs,
               and generation counter for idempotent transitions.

        Output:
            None.

        Edge Cases Considered:
            - Prevents duplicate advancement when the same verified action triggers twice.
        """
        self._lock = threading.Lock()
        self._step_index: dict[str, int] = {}
        self._completed_steps: dict[str, set[str]] = {}
        self._seen_verifications: dict[str, set[str]] = {}

    def current_step(
        self,
        session_id: str,
        steps: list[TeachingStepSpec],
    ) -> TeachingStepSpec | None:
        """
        Input:
            session_id (str):
                Active learner session ID.
            steps (list[TeachingStepSpec]):
                Ordered lesson step list.

        Processing:
            1. Look up session's current step index (default 0).
            2. Return active step or None when all steps are complete.

        Output:
            TeachingStepSpec | None:
                Current step specification or None if task completed.

        Edge Cases Considered:
            - Empty step list returns None cleanly.
        """
        if not steps:
            return None
        with self._lock:
            idx = self._step_index.get(session_id, 0)
            if idx >= len(steps):
                return None
            return steps[idx]

    def decide(
        self,
        session_id: str,
        steps: list[TeachingStepSpec],
        verification: TeachingActionVerificationResult,
    ) -> tuple[ProgressionDecision, TeachingStepSpec | None, bool]:
        """
        Input:
            session_id (str):
                Active learner session ID.
            steps (list[TeachingStepSpec]):
                Ordered practical steps for the active task.
            verification (TeachingActionVerificationResult):
                Expected-vs-observed verification result.

        Processing:
            1. Check idempotency keys (`verification_id` and already-completed `step_id`).
            2. On `CORRECT` or `VALID_ALTERNATIVE`, advance index atomically once.
            3. On `INCORRECT` / `PARTIALLY_CORRECT`, request corrective annotation (no advance).
            4. On `IN_PROGRESS`, continue observing silently.
            5. On `UNCERTAIN` / `INSUFFICIENT_EVIDENCE`, stay on current step and request view.

        Output:
            tuple[ProgressionDecision, TeachingStepSpec | None, bool]:
                `(decision, next_or_current_step, advanced)`.

        Edge Cases Considered:
            - Duplicate verification IDs never advance the lesson twice.
            - Stale verdicts targeting an already-completed step are ignored safely.
        """
        with self._lock:
            seen = self._seen_verifications.setdefault(session_id, set())
            completed = self._completed_steps.setdefault(session_id, set())
            idx = self._step_index.get(session_id, 0)

            if verification.verification_id in seen:
                curr = steps[idx] if idx < len(steps) else None
                return ProgressionDecision.WAIT_FOR_ACTION, curr, False
            seen.add(verification.verification_id)

            if idx >= len(steps):
                return ProgressionDecision.COMPLETE_TASK, None, False

            curr_step = steps[idx]
            if verification.step_id and verification.step_id != curr_step.step_id:
                return ProgressionDecision.WAIT_FOR_ACTION, curr_step, False

            status = verification.verification_status
            if status in (VerificationStatus.CORRECT, VerificationStatus.VALID_ALTERNATIVE):
                if curr_step.step_id in completed:
                    return ProgressionDecision.WAIT_FOR_ACTION, curr_step, False
                completed.add(curr_step.step_id)
                idx += 1
                self._step_index[session_id] = idx
                if idx >= len(steps):
                    return ProgressionDecision.COMPLETE_TASK, None, True
                return ProgressionDecision.ADVANCE_TO_NEXT_STEP, steps[idx], True

            if status in (VerificationStatus.INCORRECT, VerificationStatus.PARTIALLY_CORRECT):
                return ProgressionDecision.GENERATE_CORRECTIVE_ANNOTATION, curr_step, False

            if status == VerificationStatus.IN_PROGRESS:
                return ProgressionDecision.CONTINUE_OBSERVING, curr_step, False

            return ProgressionDecision.REQUEST_BETTER_VIEW, curr_step, False

    def reset_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session ID to reset.

        Processing:
            1. Clear step index, completed steps, and idempotency sets.

        Output:
            None.

        Edge Cases Considered:
            - Safe on unseen session IDs.
        """
        with self._lock:
            self._step_index.pop(session_id, None)
            self._completed_steps.pop(session_id, None)
            self._seen_verifications.pop(session_id, None)
