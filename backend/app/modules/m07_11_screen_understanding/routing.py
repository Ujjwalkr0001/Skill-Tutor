"""Deterministic procedural matcher and strict on-demand screen-understanding router."""

from __future__ import annotations

from backend.app.modules.m07_11_screen_understanding.enums import (
    GemmaRejectionReason,
    ReasoningRoute,
    StepProgressStatus,
)
from backend.app.modules.m07_11_screen_understanding.schemas import (
    EndOfUtteranceRequest,
    ProceduralMatchResult,
    ProceduralStepSpec,
    ScreenState,
    ScreenUnderstandingPlan,
)

_VISUAL_HINTS = (
    "screen",
    "dikha",
    "dikh",
    "khula",
    "kahan",
    "where",
    "click",
    "tab",
    "button",
    "error",
    "wrong",
    "galti",
    "sahi",
    "ab kya",
    "what next",
    "next",
    "dekho",
    "look",
    "select",
    "maine",
    "yeh",
    "ye ",
    "this",
)
_NON_VISUAL_OVERRIDES = (
    "difference",
    "kya hota hai",
    "dobara samjhao",
    "repeat",
    "dheere bolo",
    "speak slowly",
    "vlookup kya",
    "what is ",
)


def is_visual_question(transcript: str) -> bool:
    """
    Input:
        transcript (str):
            Finalized learner utterance text.

    Processing:
        1. Return False for empty text or explicit conceptual/pace questions.
        2. Check membership of concise visual/spatial cue tokens.

    Output:
        bool:
            True when the question likely requires screen/camera evidence.

    Edge Cases Considered:
        - Lightweight deterministic rule check (zero paid LLM routing call).
        - Questions like "Animation aur transition mein kya difference hai?" return False.
    """
    text = transcript.strip().lower()
    if not text:
        return False
    if any(tok in text for tok in _NON_VISUAL_OVERRIDES):
        return False
    return any(tok in text for tok in _VISUAL_HINTS)


class ProceduralStateMatcher:
    """Evaluates current ScreenState against ordered task steps with zero LLM calls."""

    def match(
        self,
        screen_state: ScreenState | None,
        steps: list[ProceduralStepSpec],
    ) -> ProceduralMatchResult:
        """
        Input:
            screen_state (ScreenState | None):
                Current structured observation (e.g., from Windows UI Automation or cache).
            steps (list[ProceduralStepSpec]):
                Ordered expected steps and postconditions for the current task.

        Processing:
            1. If `screen_state` or `steps` is absent, return `INSUFFICIENT_EVIDENCE`.
            2. Build observable attribute map strictly from verified fields in `screen_state`.
            3. Evaluate postconditions for each step; return the first incomplete step
               with a crisp deterministic instruction when all required fields are observable.

        Output:
            ProceduralMatchResult:
                Local procedural match status and deterministic next instruction.

        Edge Cases Considered:
            - Never copies `postconditions` into observed values.
            - Reports `evidence_sufficient=False` when required properties are unknown.
        """
        if screen_state is None or not steps:
            return ProceduralMatchResult(
                status=StepProgressStatus.INSUFFICIENT_EVIDENCE,
                evidence_sufficient=False,
            )

        observed: dict[str, object] = {}
        if screen_state.active_tab:
            observed["active_tab"] = screen_state.active_tab
        if screen_state.application_name:
            observed["application_name"] = screen_state.application_name
        if screen_state.selected_elements:
            observed["object_selected"] = True
            observed["selected_element"] = screen_state.selected_elements[0]

        for step in steps:
            if not step.postconditions:
                return ProceduralMatchResult(
                    status=StepProgressStatus.INSUFFICIENT_EVIDENCE,
                    active_step_id=step.step_id,
                    target=step.target_description,
                    evidence_sufficient=False,
                )
            matched: list[str] = []
            unmet: list[str] = []
            missing: list[str] = []
            for key, expected in step.postconditions.items():
                if key not in observed:
                    missing.append(key)
                    continue
                if str(observed[key]).strip().lower() == str(expected).strip().lower():
                    matched.append(f"{key}={observed[key]}")
                else:
                    unmet.append(f"{key}: got={observed[key]}, expected={expected}")

            if missing:
                return ProceduralMatchResult(
                    status=StepProgressStatus.INSUFFICIENT_EVIDENCE,
                    active_step_id=step.step_id,
                    target=step.target_description,
                    matched_postconditions=matched,
                    unmet_postconditions=missing,
                    evidence_sufficient=False,
                )

            if unmet:
                return ProceduralMatchResult(
                    status=StepProgressStatus.IN_PROGRESS,
                    active_step_id=step.step_id,
                    next_instruction=step.instruction_text,
                    target=step.target_description,
                    matched_postconditions=matched,
                    unmet_postconditions=unmet,
                    evidence_sufficient=True,
                )

        return ProceduralMatchResult(
            status=StepProgressStatus.COMPLETED,
            next_instruction="Shabash! Saare steps complete ho gaye hain.",
            evidence_sufficient=True,
        )


class ScreenUnderstandingRouter:
    """Selects the cheapest reliable route and strictly gates on-demand Gemma 4 calls."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Instantiate deterministic `ProceduralStateMatcher`.

        Output:
            None.

        Edge Cases Considered:
            - Zero LLM calls inside routing itself.
        """
        self._matcher = ProceduralStateMatcher()

    def select_route(
        self,
        request: EndOfUtteranceRequest,
        screen_state: ScreenState | None,
        has_fresh_frame: bool,
    ) -> tuple[ScreenUnderstandingPlan, ProceduralMatchResult]:
        """
        Input:
            request (EndOfUtteranceRequest):
                Completed (or partial) learner utterance request.
            screen_state (ScreenState | None):
                Current structured local screen state, if available.
            has_fresh_frame (bool):
                True when a fresh authorized screenshot/camera frame is available.

        Processing:
            1. Block immediately if permission is revoked or utterance is NOT finalized.
            2. Bypass visual processing completely for non-visual/conceptual questions.
            3. Run deterministic `ProceduralStateMatcher`; if sufficient, pick
               `LOCAL_DETERMINISTIC` (0 LLM, 0 Gemma, 0 OCR!).
            4. If cached OCR/UIA text exists without needing visual judgment, pick
               `TEXT_LLM_CACHED`.
            5. Only when fresh visual evidence is truly needed AND a fresh frame exists,
               allow `GEMMA_VISION_ON_DEMAND`.

        Output:
            tuple[ScreenUnderstandingPlan, ProceduralMatchResult]:
                Selected route plan and local procedural match result.

        Edge Cases Considered:
            - Partial transcripts ALWAYS block Gemma (`UTTERANCE_NOT_FINALIZED`).
            - Revoked permissions ALWAYS block Gemma (`PERMISSION_REVOKED`).
        """
        empty_match = ProceduralMatchResult(status=StepProgressStatus.INSUFFICIENT_EVIDENCE)

        if not request.permission_active:
            return (
                ScreenUnderstandingPlan(
                    route=ReasoningRoute.UNAVAILABLE_INSUFFICIENT_EVIDENCE,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.PERMISSION_REVOKED,
                    reason_codes=["PERMISSION_REVOKED"],
                ),
                empty_match,
            )

        if not request.is_finalized:
            return (
                ScreenUnderstandingPlan(
                    route=ReasoningRoute.UNAVAILABLE_INSUFFICIENT_EVIDENCE,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.UTTERANCE_NOT_FINALIZED,
                    reason_codes=["WAIT_FOR_END_OF_UTTERANCE"],
                ),
                empty_match,
            )

        if not is_visual_question(request.transcript):
            return (
                ScreenUnderstandingPlan(
                    route=ReasoningRoute.BYPASS_NON_VISUAL,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.NON_VISUAL_QUESTION,
                    reason_codes=["CONCEPTUAL_QUESTION_BYPASS_VISION"],
                ),
                empty_match,
            )

        proc_match = self._matcher.match(screen_state, request.steps)
        if proc_match.evidence_sufficient and proc_match.next_instruction:
            return (
                ScreenUnderstandingPlan(
                    route=ReasoningRoute.LOCAL_DETERMINISTIC,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.LOCAL_EVIDENCE_SUFFICIENT,
                    reason_codes=["DETERMINISTIC_FAST_PATH_ZERO_LLM"],
                ),
                proc_match,
            )

        if not has_fresh_frame:
            if screen_state and (screen_state.visible_text or screen_state.active_tab):
                return (
                    ScreenUnderstandingPlan(
                        route=ReasoningRoute.TEXT_LLM_CACHED,
                        gemma_allowed=False,
                        rejection_reason=GemmaRejectionReason.NO_FRESH_FRAME,
                        reason_codes=["FALLBACK_TO_CACHED_TEXT_STATE"],
                    ),
                    proc_match,
                )
            return (
                ScreenUnderstandingPlan(
                    route=ReasoningRoute.UNAVAILABLE_INSUFFICIENT_EVIDENCE,
                    gemma_allowed=False,
                    rejection_reason=GemmaRejectionReason.NO_FRESH_FRAME,
                    reason_codes=["NO_FRESH_FRAME_NO_LOCAL_STATE"],
                ),
                proc_match,
            )

        return (
            ScreenUnderstandingPlan(
                route=ReasoningRoute.GEMMA_VISION_ON_DEMAND,
                gemma_allowed=True,
                reason_codes=["VISUAL_QUESTION_LOCAL_INSUFFICIENT_END_OF_UTTERANCE"],
            ),
            proc_match,
        )
