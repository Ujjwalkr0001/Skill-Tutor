"""Intelligent intervention policy, memory/deduplication, and pre-speech scheduler."""

from __future__ import annotations

from collections import deque

from pydantic import BaseModel, Field

from backend.app.modules.m07_7_realtime_tutor.enums import (
    ActionLifecycle,
    CorrectnessState,
    InterventionType,
)
from backend.app.modules.m07_7_realtime_tutor.schemas import (
    InterventionDecision,
    TemporalVerificationResult,
)


class InterventionMemory(BaseModel):
    """Per-session intervention history preventing spam and repeated corrections."""

    last_intervention_id: str | None = None
    last_intervention_type: InterventionType | None = None
    last_intervention_delivered_at_ms: float | None = None
    last_corrected_signature: str | None = None
    last_advanced_step_id: str | None = None
    correction_attempt_count: int = 0
    cooldown_ms: float = 5000.0
    delivered_history: list[str] = Field(default_factory=list)


def evaluate_intervention_policy(
    session_id: str,
    verification: TemporalVerificationResult,
    memory: InterventionMemory,
    now_ms: float,
    state_version: int,
    mistake_confirmed: bool = False,
    self_corrected: bool = False,
    learner_asked_question: bool = False,
    learner_requested_repeat: bool = False,
    learner_is_speaking: bool = False,
    tutor_is_speaking: bool = False,
) -> InterventionDecision:
    """
    Input:
        session_id (str):
            Active session identifier.
        verification (TemporalVerificationResult):
            Latest causal temporal verification result.
        memory (InterventionMemory):
            Session history preventing repetitive feedback.
        now_ms (float):
            Current monotonic time in milliseconds.
        state_version (int):
            Current stabilized state version bound to this decision.
        mistake_confirmed (bool):
            True only after deviation persistence/severity threshold is met.
        self_corrected (bool):
            True when learner resolved a prior deviation independently.
        learner_asked_question (bool):
            True when learner explicitly asked a question.
        learner_requested_repeat (bool):
            True when learner requested repetition.
        learner_is_speaking (bool):
            True while VAD/STT reports active learner speech.
        tutor_is_speaking (bool):
            True while tutor audio is actively playing.

    Processing:
        1. Prioritize direct learner questions (never suppressed by correction cooldowns).
        2. Prioritize repeat requests.
        3. Cancel obsolete pending corrections immediately on `self_corrected`.
        4. Remain SILENT (`WAIT`) while learner is speaking or action is `IN_PROGRESS`.
        5. Advance step ONCE on verified `CORRECT` / `VALID_ALTERNATIVE`.
        6. Speak concise correction ONLY when `mistake_confirmed=True` and not
           deduplicated by signature/cooldown.

    Output:
        InterventionDecision:
            Explicit decision specifying `should_speak`, priority, and reason codes.

    Edge Cases Considered:
        - Silence (`WAIT`, `should_speak=False`) is treated as a first-class good action.
        - Never suppresses a direct learner question due to an unrelated correction cooldown.
    """
    if learner_asked_question:
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            related_action_id=verification.action_id,
            intervention_type=InterventionType.ANSWER_QUESTION,
            should_speak=True,
            priority=2,
            reason_codes=["LEARNER_QUESTION"],
            earliest_delivery_at=now_ms,
            required_state_version=state_version,
        )

    if learner_requested_repeat:
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            related_action_id=verification.action_id,
            intervention_type=InterventionType.EXPLAIN_DIFFERENTLY,
            should_speak=True,
            priority=3,
            reason_codes=["REPEAT_REQUESTED"],
            earliest_delivery_at=now_ms,
            required_state_version=state_version,
        )

    if self_corrected:
        memory.last_corrected_signature = None
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            related_action_id=verification.action_id,
            intervention_type=InterventionType.CANCEL_PENDING_RESPONSE,
            should_speak=False,
            priority=1,
            reason_codes=["SELF_CORRECTION_PRESERVED"],
            required_state_version=state_version,
        )

    if learner_is_speaking:
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            intervention_type=InterventionType.WAIT,
            should_speak=False,
            priority=6,
            reason_codes=["LEARNER_SPEAKING"],
            required_state_version=state_version,
        )

    if verification.verdict in (CorrectnessState.CORRECT, CorrectnessState.VALID_ALTERNATIVE):
        if memory.last_advanced_step_id == verification.step_id:
            return InterventionDecision(
                session_id=session_id,
                related_step_id=verification.step_id,
                intervention_type=InterventionType.WAIT,
                should_speak=False,
                priority=7,
                reason_codes=["STEP_ALREADY_ADVANCED"],
                required_state_version=state_version,
            )
        memory.last_advanced_step_id = verification.step_id
        memory.last_corrected_signature = None
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            related_action_id=verification.action_id,
            intervention_type=InterventionType.ADVANCE_STEP,
            should_speak=True,
            priority=4,
            reason_codes=["EXPECTED_OUTCOME_VERIFIED"],
            earliest_delivery_at=now_ms,
            required_state_version=state_version,
        )

    if verification.action_lifecycle == ActionLifecycle.IN_PROGRESS and not mistake_confirmed:
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            intervention_type=InterventionType.WAIT,
            should_speak=False,
            priority=8,
            reason_codes=["ACTION_IN_PROGRESS_SILENCE"],
            required_state_version=state_version,
        )

    if verification.verdict == CorrectnessState.UNCERTAIN:
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            intervention_type=InterventionType.WAIT,
            should_speak=False,
            priority=8,
            reason_codes=["INSUFFICIENT_EVIDENCE_WAIT"],
            required_state_version=state_version,
        )

    if mistake_confirmed:
        signature = "|".join(sorted(verification.violated_conditions))
        if memory.last_corrected_signature == signature and (
            memory.last_intervention_delivered_at_ms is not None
            and (now_ms - memory.last_intervention_delivered_at_ms) < memory.cooldown_ms
        ):
            return InterventionDecision(
                session_id=session_id,
                related_step_id=verification.step_id,
                intervention_type=InterventionType.WAIT,
                should_speak=False,
                priority=7,
                reason_codes=["DUPLICATE_CORRECTION_SUPPRESSED"],
                required_state_version=state_version,
            )
        if tutor_is_speaking:
            return InterventionDecision(
                session_id=session_id,
                related_step_id=verification.step_id,
                intervention_type=InterventionType.WAIT,
                should_speak=False,
                priority=6,
                reason_codes=["TUTOR_ALREADY_SPEAKING"],
                required_state_version=state_version,
            )
        memory.last_corrected_signature = signature
        memory.correction_attempt_count += 1
        return InterventionDecision(
            session_id=session_id,
            related_step_id=verification.step_id,
            related_action_id=verification.action_id,
            intervention_type=InterventionType.CORRECT_MISTAKE,
            should_speak=True,
            priority=3,
            reason_codes=["SUSTAINED_DEVIATION_CONFIRMED"],
            earliest_delivery_at=now_ms,
            expiration_at=now_ms + 8000.0,
            required_state_version=state_version,
        )

    return InterventionDecision(
        session_id=session_id,
        related_step_id=verification.step_id,
        intervention_type=InterventionType.WAIT,
        should_speak=False,
        priority=8,
        reason_codes=["OBSERVING_SILENTLY"],
        required_state_version=state_version,
    )


class InterventionScheduler:
    """Bounded scheduler that revalidates every intervention immediately before speech."""

    def __init__(self, max_pending: int = 8) -> None:
        """
        Input:
            max_pending (int):
                Maximum queued interventions awaiting speech playback.

        Processing:
            1. Initialize bounded pending queue.

        Output:
            None: Initializes InterventionScheduler.

        Edge Cases Considered:
            - Prevents backlog of outdated corrections.
        """
        self._pending: deque[InterventionDecision] = deque(maxlen=max(1, max_pending))
        self._cancelled_count = 0

    def enqueue(self, decision: InterventionDecision) -> None:
        """
        Input:
            decision (InterventionDecision):
                Approved decision with `should_speak=True`.

        Processing:
            1. If `CANCEL_PENDING_RESPONSE`, clear older queued corrections immediately.
            2. Otherwise append decision and keep queue ordered by priority.

        Output:
            None.

        Edge Cases Considered:
            - Drops non-speaking `WAIT` decisions automatically.
        """
        if decision.intervention_type == InterventionType.CANCEL_PENDING_RESPONSE:
            self._cancelled_count += len(self._pending)
            self._pending.clear()
            return
        if not decision.should_speak:
            return
        self._pending.append(decision)
        ordered = sorted(self._pending, key=lambda d: d.priority)
        self._pending.clear()
        self._pending.extend(ordered)

    def pop_valid_for_speech(
        self,
        now_ms: float,
        current_state_version: int,
        current_step_id: str,
        learner_is_speaking: bool = False,
    ) -> InterventionDecision | None:
        """
        Input:
            now_ms (float):
                Current monotonic timestamp in ms.
            current_state_version (int):
                Latest stabilized state version in session.
            current_step_id (str):
                Currently active step ID.
            learner_is_speaking (bool):
                True if learner is actively speaking right now.

        Processing:
            1. Discard expired, step-mismatched, or state-version-stale queued decisions.
            2. Defer if learner is currently speaking.
            3. Return highest-priority still-valid decision, or None.

        Output:
            InterventionDecision | None:
                Validated intervention cleared for speech synthesis/playback, or None.

        Edge Cases Considered:
            - Guarantees stale feedback is never delivered just because audio was queued.
        """
        if learner_is_speaking:
            return None
        while self._pending:
            cand = self._pending.popleft()
            if cand.expiration_at is not None and now_ms > cand.expiration_at:
                self._cancelled_count += 1
                continue
            if cand.intervention_type not in (
                InterventionType.ANSWER_QUESTION,
                InterventionType.EXPLAIN_DIFFERENTLY,
            ):
                if cand.related_step_id != current_step_id:
                    self._cancelled_count += 1
                    continue
                if cand.required_state_version != current_state_version:
                    self._cancelled_count += 1
                    continue
            return cand
        return None

    @property
    def cancelled_count(self) -> int:
        """
        Input:
            None.

        Processing:
            1. Return total cancelled/stale interventions dropped before speech.

        Output:
            int:
                Cancelled intervention count.

        Edge Cases Considered:
            - Starts at zero.
        """
        return self._cancelled_count
