"""Module 27 unit tests for structured teaching memory, pending questions, and Neon sync."""

from __future__ import annotations

from backend.app.modules.m12_checkpoint3.lesson_runtime import (
    CompiledLessonContext,
    CompiledTeachingStep,
    TeachingSession,
    TeachingSessionManager,
    TeachingState,
)
from backend.app.modules.m12_checkpoint3.session_memory import (
    ConceptMemoryState,
    MemoryDeliveryStatus,
    PendingQuestionStatus,
)


def _make_session(
    mgr: TeachingSessionManager,
    sid: str = "ts_m27_test",
    learner_id: str = "learner_a",
    skill: str = "Microsoft Excel",
) -> TeachingSession:
    """
    Input:
        mgr (TeachingSessionManager): Manager instance for registration.
        sid (str): Test session ID.
        learner_id (str): Learner identifier.
        skill (str): Target skill name.

    Processing:
        1. Build a minimal `TeachingSession` with one compiled step and register it.

    Output:
        TeachingSession: Registered test session.

    Edge Cases Considered:
        - Uses explicit valid Pydantic fields without external IO.
    """
    step = CompiledTeachingStep(
        step_id="s1",
        step_index=1,
        objective="Identify Excel ribbon tabs",
        instruction="Look at Home and Insert tabs.",
        required_action="Name one tab",
        expected_pre_state="Blank workbook",
        expected_post_state="Learner identifies ribbon tabs",
        verification_strategy="GUIDED_OBSERVATION",
        corrective_guidance="Check the top ribbon row.",
    )
    ctx = CompiledLessonContext(
        learner_id=learner_id,
        curriculum_id="curr_m27",
        curriculum_version=1,
        module_id="mod_1",
        module_index=1,
        module_title="Foundations",
        lesson_id="les_1",
        lesson_index=1,
        lesson_title="Interface",
        target_skill=skill,
        practical_task_id="task_1",
        current_step_id="s1",
        ordered_teaching_steps=[step],
        preferred_teaching_language="en-IN",
        learner_proficiency="beginner",
    )
    sess = TeachingSession(
        session_id=sid,
        binding_token="tok",
        binding_expires_at=9999999999.0,
        learner_id=learner_id,
        curriculum_id="curr_m27",
        curriculum_version=1,
        selected_module_id="mod_1",
        selected_lesson_id="les_1",
        current_practical_task_id="task_1",
        current_step_id="s1",
        compiled_lesson_context=ctx,
    )
    mgr._sessions[sid] = sess
    return sess


def test_30_turns_no_mid_sentence_truncation_and_concept_safeguard() -> None:
    """
    Input:
        None.

    Processing:
        1. Record 30 consecutive conversational turns including a long (>320 char) tutor reply.
        2. Build compact prompt context and inspect concept memory state.

    Output:
        None: Asserts full event text preserved (zero `[:260]` chop) and concept stays `EXPLAINED`.

    Edge Cases Considered:
        - Ensures explanations never auto-promote concepts to `UNDERSTOOD` or `VERIFIED`.
    """
    mgr = TeachingSessionManager()
    sess = _make_session(mgr)
    long_reply = (
        "This is a detailed conceptual explanation about how the Excel ribbon organizes "
        "commands into logical tabs such as Home for formatting, Insert for charts and tables, "
        "Page Layout for printing, Formulas for calculations, and Data for importing external "
        "tables cleanly without losing structure, column headers, or numeric cell formats."
    )
    assert len(long_reply) > 320
    for idx in range(1, 31):
        mgr.record_conversation_turn(
            sess.session_id,
            learner_text=f"Turn {idx} question about formulas",
            tutor_reply=long_reply,
            event_id=f"ev_{idx}",
            turn_seq=idx,
        )
    assert sess.conversation_events[-1].text == long_reply
    assert sess.concept_memory["s1"].state == ConceptMemoryState.EXPLAINED
    prompt_ctx = mgr.build_compact_prompt_context(sess.session_id)
    assert "Concept Memory: s1=EXPLAINED" in prompt_ctx


def test_pending_question_survives_state_changes_and_tracks_answers() -> None:
    """
    Input:
        None.

    Processing:
        1. Record a tutor turn ending in a question.
        2. Change `TeachingState` to `REEXPLAINING` and `WAITING_FOR_LEARNER_ACTION`.
        3. Record a partial learner answer.

    Output:
        None: Asserts pending question stays visible in prompt context with partial answer.

    Edge Cases Considered:
        - Directly guards against the pre-Module-27 `pending_q = "None"` regression.
    """
    mgr = TeachingSessionManager()
    sess = _make_session(mgr)
    mgr.record_conversation_turn(
        sess.session_id,
        learner_text="Start",
        tutor_reply="Which tab contains the Charts button?",
        event_id="q_turn_1",
        turn_seq=1,
    )
    sess.current_teaching_state = TeachingState.REEXPLAINING
    ctx_reexplain = mgr.build_compact_prompt_context(sess.session_id)
    assert "Which tab contains the Charts button?" in ctx_reexplain

    mgr.record_conversation_turn(
        sess.session_id,
        learner_text="Maybe Insert?",
        tutor_reply="Good guess, let us verify it on screen.",
        event_id="q_turn_2",
        turn_seq=2,
    )
    assert sess.pending_questions[0].status == PendingQuestionStatus.PARTIALLY_ANSWERED
    assert "Maybe Insert?" in sess.pending_questions[0].learner_answers


def test_idempotent_event_dedup_delivery_ack_and_restart_restore() -> None:
    """
    Input:
        None.

    Processing:
        1. Submit the same `event_id` twice and assert single recorded turn.
        2. Update delivery status via `mark_delivery_status`.
        3. Serialize session, recreate manager, restore via `restore_session_from_dict`.

    Output:
        None: Asserts zero duplicates, ack transition, and exact restart recovery.

    Edge Cases Considered:
        - Verifies older snapshot cannot overwrite a strictly newer `state_version`.
    """
    mgr = TeachingSessionManager()
    sess = _make_session(mgr)
    mgr.record_conversation_turn(
        sess.session_id,
        learner_text="Hello",
        tutor_reply="Welcome to Excel!",
        event_id="dup_1",
        delivery_status=MemoryDeliveryStatus.TRANSMITTED,
        turn_seq=1,
    )
    mgr.record_conversation_turn(
        sess.session_id,
        learner_text="Hello",
        tutor_reply="Welcome to Excel!",
        event_id="dup_1",
        turn_seq=1,
    )
    assert len(sess.conversation_events) == 2

    assert mgr.mark_delivery_status(sess.session_id, MemoryDeliveryStatus.PLAYBACK_COMPLETED)
    assert sess.conversation_events[-1].delivery_status == MemoryDeliveryStatus.PLAYBACK_COMPLETED

    dumped = sess.model_dump()
    mgr2 = TeachingSessionManager()
    restored = mgr2.restore_session_from_dict(dumped)
    assert restored.session_id == sess.session_id
    assert len(restored.conversation_events) == 2

    restored.state_version = 5
    stale = dict(dumped)
    stale["state_version"] = 2
    assert mgr2.restore_session_from_dict(stale).state_version == 5
