"""Expected-vs-observed action verification decoupled from action completion."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.enums import (
    ActionLifecycleStatus,
    VerificationStatus,
)
from backend.app.modules.m07_10_visual_teaching.schemas import (
    TeachingActionVerificationResult,
    TeachingStepSpec,
)


class ClosedLoopActionVerifier:
    """Provisional procedural verifier comparing actual observed attributes vs expected state."""

    def verify_step(
        self,
        session_id: str,
        step: TeachingStepSpec,
        observed_features: dict[str, Any],
        action_lifecycle: ActionLifecycleStatus,
        annotation_id: str = "",
        error_localization: BoundingBox | None = None,
        observed_state_ids: list[str] | None = None,
    ) -> TeachingActionVerificationResult:
        """
        Input:
            session_id (str):
                Active learner session ID.
            step (TeachingStepSpec):
                Current step holding `expected_state` and `valid_alternatives`.
            observed_features (dict[str, Any]):
                Actual observed state dictionary (NEVER copied from `expected_state`).
            action_lifecycle (ActionLifecycleStatus):
                Temporal execution status of the learner's action.
            annotation_id (str):
                Currently displayed annotation ID linked to this verification.
            error_localization (BoundingBox | None):
                Optional localized error region when available.
            observed_state_ids (list[str] | None):
                Provenance frame/observation identifiers.

        Processing:
            1. If action is still `IN_PROGRESS` or `STARTED`, return `IN_PROGRESS` verdict
               so the tutor waits without premature interruption.
            2. If `observed_features` is empty, return `INSUFFICIENT_EVIDENCE`.
            3. Evaluate every key in `step.expected_state` against `observed_features`.
            4. Check `step.valid_alternatives` when primary criteria are not met.
            5. Return `CORRECT`, `VALID_ALTERNATIVE`, `PARTIALLY_CORRECT`, or `INCORRECT`
               with explicit satisfied/unsatisfied/unobservable criteria.

        Output:
            TeachingActionVerificationResult:
                Structured verdict separating completion from correctness.

        Edge Cases Considered:
            - Action may be `COMPLETED` yet `INCORRECT` (e.g., learner clicked Transitions
              instead of Animations).
            - Never fabricates missing observations as successful.
        """
        if action_lifecycle in (
            ActionLifecycleStatus.STARTED,
            ActionLifecycleStatus.IN_PROGRESS,
            ActionLifecycleStatus.START_CANDIDATE,
        ):
            return TeachingActionVerificationResult(
                session_id=session_id,
                step_id=step.step_id,
                annotation_id=annotation_id,
                observed_state_ids=observed_state_ids or [],
                action_lifecycle_status=action_lifecycle,
                verification_status=VerificationStatus.IN_PROGRESS,
                confidence=0.5,
                limitations=["Learner action still in progress; awaiting completion evidence."],
            )

        if not observed_features or not step.expected_state:
            return TeachingActionVerificationResult(
                session_id=session_id,
                step_id=step.step_id,
                annotation_id=annotation_id,
                observed_state_ids=observed_state_ids or [],
                action_lifecycle_status=action_lifecycle,
                verification_status=VerificationStatus.INSUFFICIENT_EVIDENCE,
                confidence=0.0,
                limitations=["Insufficient observed state attributes to verify expected outcome."],
            )

        satisfied: list[str] = []
        unsatisfied: list[str] = []
        unobservable: list[str] = []
        mistakes: list[str] = []

        for key, expected_val in step.expected_state.items():
            if key not in observed_features or observed_features[key] is None:
                unobservable.append(f"{key} (expected={expected_val})")
                continue
            actual_val = observed_features[key]
            if str(actual_val).strip().lower() == str(expected_val).strip().lower():
                satisfied.append(f"{key}={actual_val}")
            else:
                unsatisfied.append(f"{key}: got={actual_val}, expected={expected_val}")
                mistakes.append(f"Expected {key}='{expected_val}' but observed '{actual_val}'.")

        if not unsatisfied and not unobservable:
            return TeachingActionVerificationResult(
                session_id=session_id,
                step_id=step.step_id,
                annotation_id=annotation_id,
                observed_state_ids=observed_state_ids or [],
                action_lifecycle_status=ActionLifecycleStatus.COMPLETED,
                verification_status=VerificationStatus.CORRECT,
                satisfied_criteria=satisfied,
                confidence=0.92,
                evidence_references=list(observed_state_ids or []),
            )

        # Check declared valid alternatives before marking incorrect
        for alt in step.valid_alternatives:
            if alt and all(
                str(observed_features.get(k, "")).strip().lower() == str(v).strip().lower()
                for k, v in alt.items()
            ):
                return TeachingActionVerificationResult(
                    session_id=session_id,
                    step_id=step.step_id,
                    annotation_id=annotation_id,
                    observed_state_ids=observed_state_ids or [],
                    action_lifecycle_status=ActionLifecycleStatus.COMPLETED,
                    verification_status=VerificationStatus.VALID_ALTERNATIVE,
                    satisfied_criteria=[f"{k}={v}" for k, v in alt.items()],
                    valid_alternative=True,
                    confidence=0.88,
                    evidence_references=list(observed_state_ids or []),
                )

        if satisfied and unsatisfied:
            status = VerificationStatus.PARTIALLY_CORRECT
        elif unsatisfied:
            status = VerificationStatus.INCORRECT
        else:
            status = VerificationStatus.UNCERTAIN

        return TeachingActionVerificationResult(
            session_id=session_id,
            step_id=step.step_id,
            annotation_id=annotation_id,
            observed_state_ids=observed_state_ids or [],
            action_lifecycle_status=(
                ActionLifecycleStatus.COMPLETED
                if unsatisfied
                else action_lifecycle
            ),
            verification_status=status,
            satisfied_criteria=satisfied,
            unsatisfied_criteria=unsatisfied,
            unobservable_criteria=unobservable,
            detected_mistakes=mistakes,
            error_localization=error_localization if unsatisfied else None,
            confidence=0.85 if unsatisfied else 0.35,
            evidence_references=list(observed_state_ids or []),
        )
