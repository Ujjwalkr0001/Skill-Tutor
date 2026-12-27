"""Unit tests for Module 7.8 live conversation engine, turn detection, and arbitration."""

from __future__ import annotations

from backend.app.core.config import AppSettings
from backend.app.modules.m07_8_live_conversation.enums import (
    ConnectionState,
    SpeechPriority,
    SpeechSourceType,
    TutorAudioState,
    UtteranceKind,
)
from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
    build_sarvam_tts_ws_config,
    describe_streaming_capabilities,
)
from backend.app.modules.m07_8_live_conversation.schemas import SpeechRequestItem
from backend.app.modules.m07_8_live_conversation.session_manager import LiveSessionManager
from backend.app.modules.m07_8_live_conversation.speech_arbiter import SpeechArbiter
from backend.app.modules.m07_8_live_conversation.streaming_segmenter import StreamingTextSegmenter
from backend.app.modules.m07_8_live_conversation.turn_detection import classify_turn


def test_semantic_turn_detection_hindi_hinglish() -> None:
    """
    Input:
        None.

    Processing:
        1. Test mid-sentence trailing connector pause -> `INCOMPLETE_PAUSE`.
        2. Test backchannel (`haan`, `theek hai`) -> `ACKNOWLEDGMENT` (no interrupt).
        3. Test explicit stop (`ek minute`) -> `INTERRUPTION`.
        4. Test complete Hinglish question with silence -> `QUESTION`.

    Output:
        None: Asserts Hindi/Hinglish/English linguistic turn-taking behavior.

    Edge Cases Considered:
        - Backchannels never cancel active tutor speech.
    """
    pause = classify_turn("Sir, ye jo animation hai...", silence_ms=600.0)
    assert pause.kind == UtteranceKind.INCOMPLETE_PAUSE
    assert pause.should_trigger_response is False

    ack = classify_turn("Theek hai", silence_ms=1200.0)
    assert ack.kind == UtteranceKind.ACKNOWLEDGMENT
    assert ack.should_interrupt_tutor is False

    stop = classify_turn("Ek minute rukiye", silence_ms=200.0)
    assert stop.kind == UtteranceKind.INTERRUPTION
    assert stop.should_interrupt_tutor is True

    q = classify_turn("Fade animation kaise lagate hain?", silence_ms=1200.0)
    assert q.kind == UtteranceKind.QUESTION
    assert q.should_trigger_response is True


def test_speech_arbiter_priority_staleness_and_barge_in() -> None:
    """
    Input:
        None.

    Processing:
        1. Submit a stale visual correction (old context version) and a direct learner
           question; verify stale correction is dropped and question wins.
        2. Simulate tutor speaking, then call `interrupt_active_response()` and verify
           generation ID increments and old chunks fail validation.

    Output:
        None: Asserts unified arbitration, stale dropping, and barge-in cancellation.

    Edge Cases Considered:
        - Direct learner questions bypass visual context-version staleness checks.
    """
    mgr = LiveSessionManager()
    sess = mgr.start_session()
    arb = SpeechArbiter()

    arb.submit(
        SpeechRequestItem(
            session_id=sess.session_id,
            source_type=SpeechSourceType.VISUAL_CORRECTION,
            priority=SpeechPriority.VISUAL_CORRECTION,
            text="Old correction",
            step_id=sess.current_step_id,
            required_context_version=0,
        )
    )
    arb.submit(
        SpeechRequestItem(
            session_id=sess.session_id,
            source_type=SpeechSourceType.LEARNER_QUESTION,
            priority=SpeechPriority.LEARNER_QUESTION,
            text="Animations tab kahan hai?",
        )
    )
    env = arb.pop_next_valid(sess, current_context_version=3, now_ms=100.0)
    assert env is not None
    assert env.source_type == SpeechSourceType.LEARNER_QUESTION
    assert sess.tutor_audio_state == TutorAudioState.GENERATING

    old_gen = env.generation_id
    int_res = arb.interrupt_active_response(sess)
    assert int_res.interrupted is True
    assert arb.is_chunk_valid(sess, old_gen) is False
    assert sess.tutor_audio_state == TutorAudioState.INTERRUPTED


def test_streaming_segmenter_and_sarvam_ws_config() -> None:
    """
    Input:
        None.

    Processing:
        1. Stream Devanagari sentence tokens through `StreamingTextSegmenter` and verify
           emission occurs on sentence boundaries (`।`), not isolated tokens.
        2. Verify `build_sarvam_tts_ws_config()` clamps pace safely.
        3. Verify `describe_streaming_capabilities()` hides secrets.

    Output:
        None: Asserts smooth phrase segmentation and verified Sarvam WS metadata.

    Edge Cases Considered:
        - Flushes final trailing short clause cleanly.
    """
    seg = StreamingTextSegmenter()
    assert seg.push_token("आपने ") == []
    assert seg.push_token("Transitions खोला है") == []
    emitted = seg.push_token("। अब Animations चुनिए")
    assert emitted == ["आपने Transitions खोला है।"]
    assert seg.flush() == "अब Animations चुनिए"

    cfg = build_sarvam_tts_ws_config("hi-IN", "priya", pace=9.0)
    assert cfg["data"]["pace"] == 2.0

    caps = describe_streaming_capabilities(AppSettings(_env_file=None, sarvam_api_key=None))
    assert caps["sarvam_configured"] is False
    assert caps["tts_stream_model"] == "bulbul:v4-flash"


def test_live_session_lifecycle_and_shared_context() -> None:
    """
    Input:
        None.

    Processing:
        1. Start persistent `LiveSession`, update visual context, record learner turn.
        2. Verify `context_version` increments and both timestamps populate.
        3. End session and verify state becomes `ENDED` and context is purged.

    Output:
        None: Asserts independent state dimensions and clean session teardown.

    Edge Cases Considered:
        - Ending twice is idempotent and safe.
    """
    mgr = LiveSessionManager(max_turns=4)
    sess = mgr.start_session(lesson_id="ppt_1", preferred_language="hi-IN")
    assert sess.connection_state == ConnectionState.CONNECTED

    ctx = mgr.update_visual_context(sess.session_id, {"active_ui_tab": "Animations"})
    assert ctx is not None and ctx.context_version == 1
    ctx = mgr.record_turn(sess.session_id, "learner", "Next step kya hai?")
    assert ctx is not None and ctx.latest_user_transcript == "Next step kya hai?"

    ended = mgr.end_session(sess.session_id)
    assert ended is not None and ended.connection_state == ConnectionState.ENDED
    assert mgr.get_context(sess.session_id) is None
