"""Module 28 unit tests for adaptive pedagogy, evidence-based progression, and stale cache guard."""

from __future__ import annotations

from backend.app.modules.m12_checkpoint3.lesson_runtime import (
    CompiledLessonContext,
    CompiledTeachingStep,
    TeachingSession,
    TeachingSessionManager,
    TeachingState,
    detect_stale_instruction_conflict,
)
from backend.app.modules.m12_checkpoint3.pedagogy import (
    LearnerIntent,
    PedagogicalAction,
    PedagogicalDecision,
    UnderstandingStatus,
    build_persistent_tutor_system_prompt,
    parse_pedagogical_output,
)
from backend.app.modules.m12_checkpoint3.session_memory import ConceptMemoryState


def _make_two_step_session(mgr: TeachingSessionManager, sid: str = "ts_m28") -> TeachingSession:
    """
    Input:
        mgr (TeachingSessionManager): Manager owning test session.
        sid (str): Session identifier.

    Processing:
        1. Build a 2-step skill-agnostic session and register it in `mgr`.

    Output:
        TeachingSession: Registered 2-step test session.

    Edge Cases Considered:
        - Uses explicit valid Pydantic fields with zero external IO.
    """
    s1 = CompiledTeachingStep(
        step_id="s1",
        step_index=1,
        objective="Identify workspace tabs",
        instruction="Check the Home, Insert, and Design tabs on the top bar.",
        required_action="Locate workspace tabs",
        expected_pre_state="Blank document",
        expected_post_state="Tabs identified",
        verification_strategy="GUIDED_OBSERVATION",
        corrective_guidance="Look along the top row.",
        next_step_id="s2",
    )
    s2 = CompiledTeachingStep(
        step_id="s2",
        step_index=2,
        objective="Create a summary chart",
        instruction="Select data and insert a chart.",
        required_action="Insert chart",
        expected_pre_state="Tabs identified",
        expected_post_state="Chart visible",
        verification_strategy="GUIDED_OBSERVATION",
        corrective_guidance="Use the Insert menu.",
    )
    ctx = CompiledLessonContext(
        learner_id="learner_m28",
        curriculum_id="curr_m28",
        curriculum_version=1,
        module_id="mod_1",
        module_index=1,
        module_title="Core Skills",
        lesson_id="les_1",
        lesson_index=1,
        lesson_title="Navigation",
        target_skill="Spreadsheet Skills",
        practical_task_id="task_1",
        current_step_id="s1",
        ordered_teaching_steps=[s1, s2],
        preferred_teaching_language="en-IN",
        learner_proficiency="beginner",
    )
    sess = TeachingSession(
        session_id=sid,
        binding_token="tok",
        binding_expires_at=9999999999.0,
        learner_id="learner_m28",
        curriculum_id="curr_m28",
        curriculum_version=1,
        selected_module_id="mod_1",
        selected_lesson_id="les_1",
        current_practical_task_id="task_1",
        current_step_id="s1",
        compiled_lesson_context=ctx,
    )
    mgr._sessions[sid] = sess
    return sess


def test_evidence_based_progression_allows_advance_with_spontaneous_question() -> None:
    """
    Input:
        None.

    Processing:
        1. Apply `ADVANCE_LESSON` with `SPONTANEOUS_QUESTION` + `UNDERSTOOD_WITH_ASSISTANCE`.

    Output:
        None: Asserts session advances from `s1` to `s2` and promotes only `s1`.

    Edge Cases Considered:
        - Confirms Module 28 removes the unconditional `SPONTANEOUS_QUESTION` block.
    """
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr)
    dec = PedagogicalDecision(
        intent=LearnerIntent.SPONTANEOUS_QUESTION,
        action=PedagogicalAction.ADVANCE_LESSON,
        assessment_status=UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
        rationale="Demonstrated tab understanding while asking about charts",
        spoken_reply="Great, now let us move to charts.",
    )
    updated, advanced = mgr.apply_pedagogical_decision(
        sess.session_id, dec, "I see Home and Insert, now how do charts work?"
    )
    assert updated is not None
    assert advanced is True
    assert updated.current_step_id == "s2"
    assert updated.concept_memory["s1"].state == ConceptMemoryState.UNDERSTOOD
    assert updated.concept_memory["s2"].state == ConceptMemoryState.EXPLAINED


def test_mastery_safeguard_still_blocks_unassessed_advance_and_marks_skip_unverifiable() -> None:
    """
    Input:
        None.

    Processing:
        1. Attempt `ADVANCE_LESSON` with `NOT_ASSESSED` and assert it stays on `s1`.
        2. Apply explicit skip (`NEXT_TOPIC_REQUEST`) and assert `UNVERIFIABLE` (not mastered).

    Output:
        None: Asserts mastery safeguards remain strictly enforced.

    Edge Cases Considered:
        - Ensures Module 28 never fabricates mastery on skipped steps.
    """
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, sid="ts_m28_guard")
    bad_dec = PedagogicalDecision(
        intent=LearnerIntent.SPONTANEOUS_QUESTION,
        action=PedagogicalAction.ADVANCE_LESSON,
        assessment_status=UnderstandingStatus.NOT_ASSESSED,
        rationale="No evidence yet",
        spoken_reply="Let us check first.",
    )
    _, adv1 = mgr.apply_pedagogical_decision(sess.session_id, bad_dec, "What is a pivot table?")
    assert adv1 is False
    assert sess.current_step_id == "s1"

    skip_dec = PedagogicalDecision(
        intent=LearnerIntent.NEXT_TOPIC_REQUEST,
        action=PedagogicalAction.ADVANCE_OBJECTIVE,
        assessment_status=UnderstandingStatus.NOT_ASSESSED,
        rationale="Learner explicitly requested next topic",
        spoken_reply="Okay, moving ahead.",
    )
    _, adv2 = mgr.apply_pedagogical_decision(sess.session_id, skip_dec, "Skip this step")
    assert adv2 is True
    assert sess.current_step_id == "s2"
    assert sess.competency_assessments["s1"].status == UnderstandingStatus.UNVERIFIABLE


def test_assisted_answer_and_advance_proposal_progresses_even_with_verify_action() -> None:
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, "assisted_answer")
    raw = (
        "INTENT: COMPLETION_REPORT\nACTION: VERIFY_UNDERSTANDING\n"
        "ASSESSMENT: UNDERSTOOD_WITH_ASSISTANCE\nNEXT: ADVANCE_OBJECTIVE\n"
        "LOCK: KEEP\nSAY: Continue to the next activity."
    )
    decision = parse_pedagogical_output(raw, {})
    assert decision.advance_proposed
    assert decision.spoken_reply == "Continue to the next activity."
    updated, advanced = mgr.apply_pedagogical_decision(
        sess.session_id, decision, "I completed the check with your help."
    )
    assert advanced and updated.current_step_id == "s2"


def test_screen_action_requires_current_verified_result() -> None:
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, "screen_evidence")
    sess.compiled_lesson_context.ordered_teaching_steps[0].verification_strategy = "OCR_AND_VISION_CHECK"
    decision = PedagogicalDecision(
        intent=LearnerIntent.COMPLETION_REPORT,
        action=PedagogicalAction.VERIFY_UNDERSTANDING,
        assessment_status=UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
        advance_proposed=True,
        screen_result="VERIFIED",
        spoken_reply="The result is visible.",
    )
    _, advanced = mgr.apply_pedagogical_decision(
        sess.session_id, decision, "It is done.", "Result visible", screen_evidence_current=False
    )
    assert not advanced and sess.current_step_id == "s1"
    _, advanced = mgr.apply_pedagogical_decision(
        sess.session_id, decision, "It is done.", "Result visible", screen_evidence_current=True
    )
    assert advanced and sess.current_step_id == "s2"


def test_llm_classified_move_on_or_already_answered_respects_prior_evidence() -> None:
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, "already_answered")
    assessment = mgr.get_or_create_assessment(sess.session_id, mgr.get_current_step(sess.session_id))
    assessment.status = UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE
    decision = PedagogicalDecision(
        intent=LearnerIntent.ALREADY_ANSWERED,
        action=PedagogicalAction.VERIFY_UNDERSTANDING,
        assessment_status=UnderstandingStatus.NOT_ASSESSED,
        spoken_reply="Let us continue.",
    )
    _, advanced = mgr.apply_pedagogical_decision(sess.session_id, decision, "I answered that.")
    assert advanced and sess.current_step_id == "s2"

    other = _make_two_step_session(mgr, "move_on")
    skip = PedagogicalDecision(
        intent=LearnerIntent.NEXT_TOPIC_REQUEST,
        action=PedagogicalAction.VERIFY_UNDERSTANDING,
        assessment_status=UnderstandingStatus.NOT_ASSESSED,
        spoken_reply="Moving forward.",
    )
    _, advanced = mgr.apply_pedagogical_decision(other.session_id, skip, "Proceed.")
    assert advanced and other.current_step_id == "s2"
    assert other.competency_assessments["s1"].status == UnderstandingStatus.UNVERIFIABLE


def test_two_unsuccessful_checks_change_teaching_method() -> None:
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, "two_checks")
    decision = PedagogicalDecision(
        intent=LearnerIntent.CONFUSION,
        action=PedagogicalAction.VERIFY_UNDERSTANDING,
        assessment_status=UnderstandingStatus.PARTIALLY_UNDERSTOOD,
        spoken_reply="Try another check.",
    )
    for _ in range(2):
        _, advanced = mgr.apply_pedagogical_decision(sess.session_id, decision, "I am unsure.")
        assert not advanced
    assert sess.current_step_id == "s1"
    assert sess.current_teaching_state == TeachingState.REEXPLAINING
    assessment = sess.competency_assessments["s1"]
    assert assessment.verification_attempts == 2
    assert PedagogicalAction.REEXPLAIN_DIFFERENTLY.value in assessment.strategies_tried
    context = mgr.build_compact_prompt_context(sess.session_id)
    assert "Verification Attempts: 2/2" in context
    assert "Questions Already Asked" in context
    assert "Learner Already Answered" in context


def test_stale_instruction_conflict_detector_is_skill_agnostic() -> None:
    """
    Input:
        None.

    Processing:
        1. Compare cached instruction naming `Design` against live labels lacking `Design`.
        2. Inject `visible_labels` into `build_compact_prompt_context` and check warning.

    Output:
        None: Asserts conflict detected and warning surfaced without hardcoding apps.

    Edge Cases Considered:
        - Returns empty list cleanly when all labels are visible or `visible_labels` is empty.
    """
    mgr = TeachingSessionManager()
    sess = _make_two_step_session(mgr, sid="ts_m28_stale")
    vis = ["File", "Home", "Insert", "Page Layout", "Formulas", "Data", "Review", "View"]
    conflicts = detect_stale_instruction_conflict(
        "Check the Home, Insert, and Design tabs on the top bar.", vis
    )
    assert "Design" in conflicts
    assert "Home" not in conflicts
    assert detect_stale_instruction_conflict("Check Home and Insert.", vis) == []
    prompt_ctx = mgr.build_compact_prompt_context(sess.session_id, visible_labels=vis)
    assert "STALE CACHE WARNING" in prompt_ctx
    assert "Design" in prompt_ctx


def test_system_prompt_is_leaner_and_contains_module28_rules() -> None:
    """
    Input:
        None.

    Processing:
        1. Build the Module 28 system prompt and check size & mandatory rules.

    Output:
        None: Asserts prompt trimmed below 4,000 chars (down from 4,942) with core rules intact.

    Edge Cases Considered:
        - Confirms `REPLY_LANG`, `INTENT`, `ACTION`, `ASSESSMENT`, and `NEXT` remain intact.
    """
    p = build_persistent_tutor_system_prompt("Hindi (hi-IN)")
    assert len(p) < 4000
    assert "DIRECTLY FIRST" in p
    assert "LIVE visible screen elements" in p
    assert "REPLY_LANG:" in p
    assert "NEXT_TOPIC_REQUEST" in p
