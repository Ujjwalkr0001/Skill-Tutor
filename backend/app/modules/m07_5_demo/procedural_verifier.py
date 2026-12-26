"""Deterministic ExpectedState vs ObservedState verifier & Sarvam LLM feedback."""

from __future__ import annotations

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError, ProviderError
from backend.app.modules.m06_graph.schemas import ExpectedState
from backend.app.modules.m07_5_demo.sarvam_adapters import (
    LLM_MODEL,
    generate_sarvam_reasoning_response,
)
from backend.app.modules.m07_5_demo.schemas import (
    DemoStep,
    ObservedState,
    TutorFeedback,
    VerificationResult,
    VerificationVerdict,
)


def compare_procedural_states(
    expected_state: ExpectedState,
    observed_state: ObservedState,
) -> VerificationResult:
    """
    Input:
        expected_state (ExpectedState):
            Required conditions for the learner's current practical step.
        observed_state (ObservedState):
            Dynamic structured state extracted from the actual screenshot.

    Processing:
        1. Validate that required conditions exist.
        2. Evaluate each `EQUALS` / `CONTAINS` condition strictly against `observed_state`.
        3. Return `UNCERTAIN` if `active_ui_tab` is unreadable/uncertain.
        4. Return `CORRECT` when all conditions pass, or `INCORRECT` with exact
           discrepancy details when a clear mismatch is observed.

    Output:
        VerificationResult:
            Structured verdict, summaries, discrepancies, evidence, and next action.

    Edge Cases Considered:
        - Never marks the learner incorrect when the active tab is `UNCERTAIN`.
        - Never returns a hardcoded verdict; strictly evaluates observed OCR evidence.
    """
    if not expected_state.required_conditions:
        return VerificationResult(
            verdict=VerificationVerdict.UNCERTAIN,
            expected_state_summary=expected_state.state_name,
            observed_state_summary=observed_state.current_application_state,
            next_action="WAIT_FOR_ACTION",
            limitations=["ExpectedState has no verifiable required conditions."],
        )

    discrepancies: list[str] = []
    uncertain_reasons: list[str] = []

    for cond in expected_state.required_conditions:
        attr = cond.attribute
        op = cond.operator.upper()
        expected_val = str(cond.expected_value).strip()

        if attr == "active_ui_tab":
            if observed_state.active_ui_tab == "UNCERTAIN":
                uncertain_reasons.append("Active ribbon tab could not be reliably identified.")
            elif op == "EQUALS" and observed_state.active_ui_tab.lower() != expected_val.lower():
                discrepancies.append(
                    f"Expected '{expected_val}' tab, "
                    f"but observed '{observed_state.active_ui_tab}' tab."
                )
        elif attr == "visible_ui_elements":
            joined = " ".join(observed_state.visible_ui_elements).lower()
            if op == "CONTAINS" and expected_val.lower() not in joined:
                discrepancies.append(
                    f"Expected UI control '{expected_val}' not visible in current frame."
                )

    if discrepancies:
        return VerificationResult(
            verdict=VerificationVerdict.INCORRECT,
            expected_state_summary=expected_state.state_name,
            observed_state_summary=observed_state.current_application_state,
            mistake=discrepancies[0],
            discrepancies=discrepancies,
            supporting_evidence=list(observed_state.supporting_evidence),
            next_action="RETRY_CURRENT_STEP",
            limitations=list(observed_state.limitations),
        )

    if uncertain_reasons:
        return VerificationResult(
            verdict=VerificationVerdict.UNCERTAIN,
            expected_state_summary=expected_state.state_name,
            observed_state_summary=observed_state.current_application_state,
            next_action="REQUEST_CLEARER_SCREEN",
            limitations=uncertain_reasons + list(observed_state.limitations),
        )

    return VerificationResult(
        verdict=VerificationVerdict.CORRECT,
        expected_state_summary=expected_state.state_name,
        observed_state_summary=observed_state.current_application_state,
        supporting_evidence=list(observed_state.supporting_evidence),
        next_action="ADVANCE_STEP",
        limitations=list(observed_state.limitations),
    )


def _deterministic_feedback(
    step: DemoStep,
    observed: ObservedState,
    verification: VerificationResult,
    language: str,
) -> str:
    """
    Input:
        step (DemoStep):
            Current practical step.
        observed (ObservedState):
            Actual observed screen state.
        verification (VerificationResult):
            Deterministic verdict.
        language (str):
            Learner language code.

    Processing:
        1. Produce a crisp Hindi or English fallback message matching the verdict.

    Output:
        str:
            Concise spoken feedback string.

    Edge Cases Considered:
        - Used only if Sarvam LLM is unavailable or times out.
    """
    is_hi = language.lower().startswith("hi")
    if verification.verdict == VerificationVerdict.CORRECT:
        return (
            "बिल्कुल सही! बहुत अच्छा। अब अगला स्टेप कीजिए।"
            if is_hi
            else "Great job! That matches the expected step. Let's move on."
        )
    if verification.verdict == VerificationVerdict.INCORRECT:
        if observed.active_ui_tab != "UNCERTAIN":
            return (
                f"आपने {observed.active_ui_tab} टैब खोला है। कृपया {step.hindi_instruction}"
                if is_hi
                else f"You opened the {observed.active_ui_tab} tab. {step.instruction}"
            )
        return step.hindi_instruction if is_hi else step.instruction
    return (
        "अभी स्क्रीन साफ नहीं दिख रही है। कृपया PowerPoint विंडो सामने रखिए।"
        if is_hi
        else "The active tab is unclear right now. Please bring PowerPoint to the front."
    )


async def generate_tutor_feedback(
    settings: AppSettings,
    step: DemoStep,
    observed: ObservedState,
    verification: VerificationResult,
    language: str = "hi-IN",
) -> TutorFeedback:
    """
    Input:
        settings (AppSettings):
            Application settings supplying `sarvam_api_key`.
        step (DemoStep):
            Current PowerPoint lesson step.
        observed (ObservedState):
            Dynamic OCR-derived screen observation.
        verification (VerificationResult):
            Deterministic comparison verdict.
        language (str):
            Preferred teaching language code (`hi-IN` or `en-IN`).

    Processing:
        1. Build a concise system + user prompt grounded strictly in `observed`,
           `step.expected_state`, and `verification.verdict`.
        2. Call live Sarvam LLM (`sarvam-105b-conversations`) to craft a natural,
           1-sentence spoken tutoring instruction.
        3. Fall back cleanly to `_deterministic_feedback()` only if the LLM call fails
           or credentials are absent, recording the exact provider/model used.

    Output:
        TutorFeedback:
            Structured feedback with real reasoning provider, model, and latency.

    Edge Cases Considered:
        - Keeps feedback concise (1 short sentence) for snappy Bulbul TTS synthesis.
    """
    lang_label = (
        "natural simple Hindi (Devanagari) keeping English UI labels "
        "like Animations, Transitions, Fade"
    )
    if not language.lower().startswith("hi"):
        lang_label = "simple clear English"

    visible_snippet = ", ".join(observed.visible_text[:25])
    system_prompt = (
        f"You are HunarVerse AI, a warm, natural practical skill tutor watching the learner's "
        f"full screen. Reply in ONE short, specific spoken sentence in {lang_label}. "
        f"Mention what is actually on screen and give the exact concrete next action. "
        f"Never give vague phrases like 'agla step kijiye' without naming the exact button/tab."
    )
    user_prompt = (
        f"Current step: {step.title} ({step.instruction})\n"
        f"Expected: {verification.expected_state_summary}\n"
        f"Observed: {verification.observed_state_summary}\n"
        f"Visible screen text sample: {visible_snippet}\n"
        f"Verdict: {verification.verdict.value}\n"
        f"Mistake: {verification.mistake or 'None'}\n"
        f"Write ONE natural spoken response."
    )

    try:
        reply, llm_ms = await generate_sarvam_reasoning_response(
            settings=settings,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=90,
            timeout_seconds=12.0,
        )
        return TutorFeedback(
            verdict=verification.verdict,
            mistake_description=verification.mistake or "",
            corrective_instruction=step.hindi_instruction
            if language.lower().startswith("hi")
            else step.instruction,
            spoken_feedback=reply,
            pedagogical_action=verification.next_action,
            advance_step=(verification.verdict == VerificationVerdict.CORRECT),
            reasoning_provider="Sarvam AI",
            reasoning_model=LLM_MODEL,
            reasoning_latency_ms=llm_ms,
        )
    except (ConfigurationError, ProviderError):
        return TutorFeedback(
            verdict=verification.verdict,
            mistake_description=verification.mistake or "",
            corrective_instruction=step.hindi_instruction
            if language.lower().startswith("hi")
            else step.instruction,
            spoken_feedback=_deterministic_feedback(step, observed, verification, language),
            pedagogical_action=verification.next_action,
            advance_step=(verification.verdict == VerificationVerdict.CORRECT),
            reasoning_provider="deterministic-fallback",
            reasoning_model="rule-based",
            reasoning_latency_ms=0.0,
        )
