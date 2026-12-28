"""Module 28.1 unit tests for persistent adaptive teaching plan engine."""

from __future__ import annotations

from types import SimpleNamespace

from backend.app.modules.m12_checkpoint3.lesson_runtime import (
    CompiledLessonContext,
    CompiledTeachingStep,
    TeachingSessionManager,
    _steps_outside_lesson_competency,
)
from backend.app.modules.m12_checkpoint3.pedagogy import (
    LearnerIntent,
    PedagogicalAction,
    PedagogicalDecision,
    UnderstandingStatus,
)
from backend.app.modules.m12_checkpoint3.teaching_plan import (
    ActivityStatus,
    build_initial_teaching_plan,
    render_active_plan_window,
    resume_suspended_activity,
    suspend_active_for_branch,
    update_plan_from_turn,
)


def test_generated_step_scope_rejects_unrelated_competency() -> None:
    lesson = SimpleNamespace(
        title="Create a chart",
        learning_objective="Create and format a chart from selected data",
    )
    good = CompiledTeachingStep(
        step_id="s1",
        step_index=1,
        objective="Create a chart from selected data",
        instruction="Select the data and create the chart.",
        required_action="Create chart",
        expected_pre_state="Data is available",
        expected_post_state="Chart is visible",
        verification_strategy="GUIDED",
        corrective_guidance="Try again.",
    )
    bad = good.model_copy(
        update={
            "step_index": 2,
            "objective": "Practice a song",
            "required_action": "Tune the guitar",
            "visible_target_description": "Instrument",
            "expected_post_state": "Song is ready",
        }
    )
    assert _steps_outside_lesson_competency([good], "data visualization", lesson, "chart evidence") == []
    assert _steps_outside_lesson_competency([bad], "data visualization", lesson, "chart evidence") == [2]


def _make_ctx() -> CompiledLessonContext:
    """
    Input:
        None.

    Processing:
        1. Build a 2-step skill-agnostic `CompiledLessonContext` for plan tests.

    Output:
        CompiledLessonContext: Test context with two ordered steps.

    Edge Cases Considered:
        - Zero external IO or hardcoded Excel scripts.
    """
    s1 = CompiledTeachingStep(
        step_id="s1",
        step_index=1,
        objective="Understand workspace layout",
        instruction="Explore top toolbar and grid.",
        required_action="Identify main toolbar",
        expected_pre_state="Blank document",
        expected_post_state="Layout identified",
        observable_completion_conditions=["Learner names toolbar sections"],
        verification_strategy="GUIDED_OBSERVATION",
        corrective_guidance="Check top row.",
        next_step_id="s2",
    )
    s2 = CompiledTeachingStep(
        step_id="s2",
        step_index=2,
        objective="Perform basic entry",
        instruction="Type headers and values.",
        required_action="Enter sample data",
        expected_pre_state="Layout identified",
        expected_post_state="Sample data visible",
        observable_completion_conditions=["Row 1 contains headers"],
        verification_strategy="GUIDED_OBSERVATION",
        corrective_guidance="Click first cell and type.",
    )
    return CompiledLessonContext(
        learner_id="learner_p28",
        curriculum_id="curr_p28",
        curriculum_version=1,
        module_id="mod_1",
        module_index=1,
        module_title="Foundations",
        lesson_id="les_1",
        lesson_index=1,
        lesson_title="Basics",
        target_skill="Spreadsheet Basics",
        practical_task_id="task_1",
        current_step_id="s1",
        ordered_teaching_steps=[s1, s2],
        preferred_teaching_language="en-IN",
        learner_proficiency="beginner",
    )


def test_plan_creation_window_and_delivery_is_not_mastery() -> None:
    """
    Input:
        None.

    Processing:
        1. Build initial 6-activity plan (3 per step).
        2. Verify compact window shows active activity and upcoming preview.
        3. Mark first activity `DELIVERED` and verify it does NOT advance.
        4. Mark it `UNDERSTOOD` with `allow_advance=True` and verify advancement.

    Output:
        None.

    Edge Cases Considered:
        - Enforces separation between explanation delivery and mastery.
    """
    plan = build_initial_teaching_plan("ts_p1", _make_ctx())
    assert len(plan.activities) == 6
    assert plan.active_activity_id == "s1_explain"

    win = render_active_plan_window(plan, max_upcoming=2)
    assert "ACTIVE TEACHING PLAN" in win
    assert "s1_explain" not in win
    assert "Understand workspace layout" in win
    assert "Upcoming Next:" in win

    adv1, done1 = update_plan_from_turn(plan, ActivityStatus.DELIVERED, allow_advance=False)
    assert adv1 is False and done1 is False
    assert plan.active_activity_id == "s1_explain"
    assert plan.get_activity("s1_explain").status == ActivityStatus.DELIVERED

    adv2, done2 = update_plan_from_turn(
        plan, ActivityStatus.UNDERSTOOD, learner_evidence="Named toolbar", allow_advance=True
    )
    assert adv2 is True and done2 is False
    assert plan.active_activity_id == "s1_practice"


def test_suspend_and_resume_preserves_original_activity() -> None:
    """
    Input:
        None.

    Processing:
        1. Suspend active activity for a spontaneous detour.
        2. Verify `suspended_activity_id` set and status is `SUSPENDED`.
        3. Resume and confirm original activity restored.

    Output:
        None.

    Edge Cases Considered:
        - Prevents losing original teaching intention during topic branching.
    """
    plan = build_initial_teaching_plan("ts_p2", _make_ctx())
    susp = suspend_active_for_branch(plan)
    assert susp is not None
    assert plan.suspended_activity_id == "s1_explain"
    assert susp.status == ActivityStatus.SUSPENDED
    assert "Suspended Activity" in render_active_plan_window(plan)

    resumed = resume_suspended_activity(plan)
    assert resumed is not None
    assert plan.active_activity_id == "s1_explain"
    assert plan.suspended_activity_id is None
    assert resumed.status == ActivityStatus.PLANNED


def test_runtime_session_plan_persists_across_restart_and_prompt_injection() -> None:
    """
    Input:
        None.

    Processing:
        1. Create session via `TeachingSessionManager.create_session()`.
        2. Apply a decision with `UNDERSTOOD_WITH_ASSISTANCE`.
        3. Serialize, restore into a fresh manager, and verify plan state & prompt window.

    Output:
        None.

    Edge Cases Considered:
        - Confirms zero separate DB tables needed (rides inside M27 session JSONB).
    """
    mgr = TeachingSessionManager()
    sess = mgr.create_session(_make_ctx())
    assert sess.teaching_plan is not None
    assert sess.teaching_plan.active_activity_id == "s1_explain"

    dec = PedagogicalDecision(
        intent=LearnerIntent.CONCEPTUAL_ANSWER,
        action=PedagogicalAction.EXPLAIN_CONCEPT,
        assessment_status=UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
        rationale="Clear grasp of layout",
        spoken_reply="Great, now let us practice.",
    )
    mgr.apply_pedagogical_decision(sess.session_id, dec, "I see the toolbar and grid.")
    assert sess.teaching_plan.active_activity_id == "s1_practice"

    dumped = sess.model_dump()
    mgr2 = TeachingSessionManager()
    restored = mgr2.restore_session_from_dict(dumped)
    assert restored.teaching_plan is not None
    assert restored.teaching_plan.active_activity_id == "s1_practice"
    prompt_ctx = mgr2.build_compact_prompt_context(restored.session_id)
    assert "ACTIVE TEACHING PLAN" in prompt_ctx
    assert "Practice: Identify main toolbar" in prompt_ctx


def test_combined_headers_and_final_question_survive_next_turn() -> None:
    """
    Input:
        A recorded-style multilingual reply with mixed headers and two spoken steps.
    Processing:
        Parse, apply, then inspect the context for the next utterance.
    Output:
        The assessment and outstanding question survive the round trip.
    Edge Cases Considered:
        An intervening request for help must leave the question open.
    """
    from backend.app.modules.m12_checkpoint3.pedagogy import parse_pedagogical_output

    mgr = TeachingSessionManager()
    sess = mgr.create_session(_make_ctx())
    decision = parse_pedagogical_output(
        "INTENT: CLARIFICATION_REQUEST | ACTION: EXPLAIN_CONCEPT | "
        "ASSESSMENT: PARTIALLY_UNDERSTOOD\n"
        "STEP 1 | TARGET: NONE | SAY: Look at the toolbar.\n"
        "STEP 2 | TARGET: NONE | SAY: Which tool did you use?",
        {},
    )
    assert decision.assessment_status == UnderstandingStatus.PARTIALLY_UNDERSTOOD
    mgr.apply_pedagogical_decision(sess.session_id, decision, "Please explain.")
    assert "Which tool did you use?" in mgr.build_compact_prompt_context(sess.session_id)
    mgr.apply_pedagogical_decision(sess.session_id, decision, "What does this mean?")
    assert sess.pending_questions[0].learner_answers == []


def test_reordered_playback_and_retry_commit_once(monkeypatch) -> None:
    """
    Input:
        A learner report followed by a two-phrase decision and reordered acknowledgements.
    Processing:
        Deliver the last phrase first, retry the upload, then finish the first phrase.
    Output:
        One learner event, one transition, and one completed tutor event.
    Edge Cases Considered:
        A duplicate terminal acknowledgement cannot advance a second objective.
    """
    import asyncio

    from backend.app.modules.m07_5_demo import router as voice
    from backend.app.modules.m12_checkpoint3.lesson_runtime import SESSION_MANAGER

    monkeypatch.setenv("M27_DURABLE_SESSION_MEMORY_ENABLED", "false")
    sess = SESSION_MANAGER.create_session(_make_ctx())
    sid = sess.session_id
    seq = SESSION_MANAGER.allocate_turn_seq(sid, "upload-1", "I see the toolbar.")
    assert SESSION_MANAGER.allocate_turn_seq(sid, "upload-1", "I see the toolbar.") == seq
    decision = PedagogicalDecision(
        intent=LearnerIntent.CONCEPTUAL_ANSWER,
        action=PedagogicalAction.ADVANCE_OBJECTIVE,
        assessment_status=UnderstandingStatus.UNDERSTOOD_WITH_ASSISTANCE,
        spoken_reply="Correct. Now practice.",
    )
    voice._STREAM_DELIVERY[(sid, seq)] = {
        "phrases": {1: "Correct.", 2: "Now practice."},
        "decision": decision,
        "learner": "I see the toolbar.",
        "observation": "",
        "played": set(),
        "interrupted": False,
    }
    for phrase in [2, 2, 1, 1]:
        asyncio.run(voice.record_playback_ack(sid, str(seq), phrase, "playback_completed"))
        if phrase == 2:
            assert sess.current_step_id == "s1"
    assert sess.current_step_id == "s2"
    assert [event.role for event in sess.conversation_events] == ["learner", "tutor"]
    assert sess.conversation_events[-1].delivery_status.value == "PLAYBACK_COMPLETED"
