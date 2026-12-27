"""Skill-independent temporal verification, deviation persistence, and self-correction."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m07_7_realtime_tutor.enums import (
    ActionLifecycle,
    CorrectnessState,
    DeviationSeverity,
    InterventionType,
)
from backend.app.modules.m07_7_realtime_tutor.schemas import (
    ActionCompletionResult,
    DeviationState,
    TemporalVerificationResult,
    UniversalObservedState,
)


class DeviationDetector:
    """Tracks temporary deviations vs sustained mistakes using persistence duration."""

    def __init__(self, confirmation_delay_ms: float = 2500.0) -> None:
        """
        Input:
            confirmation_delay_ms (float):
                Grace window allowing learners to explore or self-correct reversible mistakes.

        Processing:
            1. Store grace window threshold and active per-session deviation map.

        Output:
            None: Initializes DeviationDetector.

        Edge Cases Considered:
            - `SAFETY_CRITICAL` deviations bypass the grace window immediately.
        """
        self._grace_ms = max(0.0, confirmation_delay_ms)
        self._active: dict[str, DeviationState] = {}

    def update(
        self,
        session_id: str,
        step_id: str,
        violated_conditions: list[str],
        now_ms: float,
        evidence: list[str],
        severity: DeviationSeverity = DeviationSeverity.LOW,
    ) -> tuple[DeviationState | None, bool, bool]:
        """
        Input:
            session_id (str):
                Active session identifier.
            step_id (str):
                Current step ID.
            violated_conditions (list[str]):
                List of currently violated condition expressions.
            now_ms (float):
                Current monotonic time in milliseconds.
            evidence (list[str]):
                Supporting observation references.
            severity (DeviationSeverity):
                Estimated mistake severity.

        Processing:
            1. If `violated_conditions` is empty and a prior deviation existed,
               mark **self-correction detected** and clear the active deviation.
            2. If a deviation matches existing violated conditions, increment persistence
               and elapsed duration.
            3. Confirm mistake only when `duration_ms >= grace_ms` OR severity is `SAFETY_CRITICAL`.

        Output:
            tuple[DeviationState | None, bool, bool]:
                `(active_deviation, mistake_confirmed, self_corrected)`.

        Edge Cases Considered:
            - Brief reversible tab switches do not trigger immediate spoken criticism.
        """
        prev = self._active.get(session_id)
        if not violated_conditions:
            if prev is not None:
                self._active.pop(session_id, None)
                return None, False, True
            return None, False, False

        if (
            prev is not None
            and prev.step_id == step_id
            and prev.violated_condition_ids == violated_conditions
        ):
            prev.last_detected_at = now_ms
            prev.duration_ms = max(0.0, now_ms - prev.first_detected_at)
            prev.persistence_count += 1
            confirmed = (
                severity == DeviationSeverity.SAFETY_CRITICAL
                or prev.duration_ms >= self._grace_ms
            )
            return prev, confirmed, False

        dev = DeviationState(
            session_id=session_id,
            step_id=step_id,
            deviation_type="CONDITION_MISMATCH",
            violated_condition_ids=list(violated_conditions),
            first_detected_at=now_ms,
            last_detected_at=now_ms,
            duration_ms=0.0,
            supporting_evidence=list(evidence),
            severity=severity,
        )
        self._active[session_id] = dev
        confirmed = severity == DeviationSeverity.SAFETY_CRITICAL or self._grace_ms == 0.0
        return dev, confirmed, False


def verify_temporal_action(
    session_id: str,
    step_id: str,
    expected_conditions: dict[str, Any],
    observed: UniversalObservedState,
    completion: ActionCompletionResult,
    deviation_detector: DeviationDetector,
    now_ms: float,
    valid_alternatives: list[dict[str, Any]] | None = None,
    severity: DeviationSeverity = DeviationSeverity.LOW,
) -> tuple[TemporalVerificationResult, bool, bool]:
    """
    Input:
        session_id (str):
            Active session identifier.
        step_id (str):
            Current practical step ID.
        expected_conditions (dict[str, Any]):
            Required conditions for the step.
        observed (UniversalObservedState):
            Latest stabilized skill-independent observation.
        completion (ActionCompletionResult):
            Lifecycle completion assessment.
        deviation_detector (DeviationDetector):
            Tracker distinguishing temporary vs sustained deviations.
        now_ms (float):
            Current monotonic time in milliseconds.
        valid_alternatives (list[dict[str, Any]] | None):
            Optional acceptable alternative condition sets.
        severity (DeviationSeverity):
            Severity level of potential deviation.

    Processing:
        1. Do NOT classify an `IN_PROGRESS` action as incorrect unless a high-severity
           condition is violated.
        2. Check valid alternative procedures before marking a mismatch incorrect.
        3. Classify missing/uncertain attributes as `UNCERTAIN` rather than `INCORRECT`.
        4. Feed violated conditions into `deviation_detector` to detect persistence
           and self-correction.

    Output:
        tuple[TemporalVerificationResult, bool, bool]:
            `(verification_result, mistake_confirmed, self_corrected)`.

    Edge Cases Considered:
        - Works identically across PowerPoint, Excel formula entry, and camera tasks.
        - Never marks incomplete actions incorrect solely for not reaching final state yet.
    """
    satisfied: list[str] = []
    violated: list[str] = []
    unverified: list[str] = []

    for attr, exp_val in expected_conditions.items():
        if attr not in observed.semantic_attributes or observed.semantic_attributes[attr] in (
            None,
            "UNCERTAIN",
        ):
            unverified.append(f"{attr}=={exp_val}")
            continue
        actual_val = observed.semantic_attributes[attr]
        if str(actual_val).strip().lower() == str(exp_val).strip().lower():
            satisfied.append(f"{attr}=={exp_val}")
        else:
            violated.append(f"{attr}!={exp_val}(got:{actual_val})")

    # Check valid alternatives before flagging deviation
    matched_alt: list[str] = []
    if violated and valid_alternatives:
        for idx, alt_conds in enumerate(valid_alternatives):
            if all(
                str(observed.semantic_attributes.get(k, "")).strip().lower()
                == str(v).strip().lower()
                for k, v in alt_conds.items()
            ):
                matched_alt.append(f"alternative_{idx + 1}")
                break

    if matched_alt:
        _, _, self_corr = deviation_detector.update(
            session_id, step_id, [], now_ms, observed.supporting_evidence, severity
        )
        return (
            TemporalVerificationResult(
                session_id=session_id,
                step_id=step_id,
                action_id=completion.action_id,
                action_lifecycle=ActionLifecycle.COMPLETED,
                verdict=CorrectnessState.VALID_ALTERNATIVE,
                satisfied_conditions=satisfied,
                valid_alternative_candidates=matched_alt,
                supporting_evidence=list(observed.supporting_evidence),
                recommended_intervention_candidates=[InterventionType.ADVANCE_STEP],
                verified_at=now_ms,
            ),
            False,
            self_corr,
        )

    if unverified and not violated:
        return (
            TemporalVerificationResult(
                session_id=session_id,
                step_id=step_id,
                action_id=completion.action_id,
                action_lifecycle=completion.lifecycle,
                verdict=CorrectnessState.UNCERTAIN,
                satisfied_conditions=satisfied,
                unverified_conditions=unverified,
                observation_limitations=list(observed.limitations),
                recommended_intervention_candidates=[InterventionType.WAIT],
                verified_at=now_ms,
            ),
            False,
            False,
        )

    if completion.is_completed and not violated:
        _, _, self_corr = deviation_detector.update(
            session_id, step_id, [], now_ms, observed.supporting_evidence, severity
        )
        return (
            TemporalVerificationResult(
                session_id=session_id,
                step_id=step_id,
                action_id=completion.action_id,
                action_lifecycle=ActionLifecycle.COMPLETED,
                verdict=CorrectnessState.CORRECT,
                satisfied_conditions=satisfied,
                supporting_evidence=list(observed.supporting_evidence),
                recommended_intervention_candidates=[InterventionType.ADVANCE_STEP],
                verified_at=now_ms,
            ),
            False,
            self_corr,
        )

    if (
        completion.lifecycle == ActionLifecycle.IN_PROGRESS
        and severity != DeviationSeverity.SAFETY_CRITICAL
    ):
        return (
            TemporalVerificationResult(
                session_id=session_id,
                step_id=step_id,
                action_id=completion.action_id,
                action_lifecycle=ActionLifecycle.IN_PROGRESS,
                verdict=CorrectnessState.NOT_EVALUATED,
                satisfied_conditions=satisfied,
                unverified_conditions=violated,
                recommended_intervention_candidates=[InterventionType.WAIT],
                verified_at=now_ms,
            ),
            False,
            False,
        )

    dev, confirmed, self_corr = deviation_detector.update(
        session_id, step_id, violated, now_ms, observed.supporting_evidence, severity
    )
    verdict = CorrectnessState.INCORRECT if confirmed else CorrectnessState.NOT_EVALUATED
    rec = [InterventionType.CORRECT_MISTAKE] if confirmed else [InterventionType.WAIT]
    return (
        TemporalVerificationResult(
            session_id=session_id,
            step_id=step_id,
            action_id=completion.action_id,
            action_lifecycle=completion.lifecycle,
            verdict=verdict,
            satisfied_conditions=satisfied,
            violated_conditions=violated,
            detected_deviations=[dev] if dev is not None else [],
            supporting_evidence=list(observed.supporting_evidence),
            observation_limitations=list(observed.limitations),
            recommended_intervention_candidates=rec,
            verified_at=now_ms,
        ),
        confirmed,
        self_corr,
    )
