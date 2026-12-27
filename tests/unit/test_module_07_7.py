"""Unit tests for Module 7.7 universal real-time action understanding & proactive tutor."""

from __future__ import annotations

from backend.app.modules.m07_7_realtime_tutor.actions import (
    ActionLifecycleManager,
    detect_action_completion,
)
from backend.app.modules.m07_7_realtime_tutor.conversation import (
    PreemptiveResponseManager,
    TurnManager,
)
from backend.app.modules.m07_7_realtime_tutor.enums import (
    ActionLifecycle,
    CorrectnessState,
    DeviationSeverity,
    EventPriority,
    EventType,
    InterventionType,
    MediaSourceType,
    SamplingMode,
)
from backend.app.modules.m07_7_realtime_tutor.evaluation import (
    RecordedStreamReplay,
    evaluate_interventions,
)
from backend.app.modules.m07_7_realtime_tutor.event_bus import RealtimeEventBus
from backend.app.modules.m07_7_realtime_tutor.intervention import (
    InterventionMemory,
    InterventionScheduler,
    evaluate_intervention_policy,
)
from backend.app.modules.m07_7_realtime_tutor.perception import (
    AdaptiveFrameSampler,
    CapabilityRegistry,
)
from backend.app.modules.m07_7_realtime_tutor.schemas import (
    AnnotationSample,
    PreparedResponse,
    RealtimeEvent,
    UniversalObservedState,
    VisualFrame,
)
from backend.app.modules.m07_7_realtime_tutor.temporal import (
    StateStabilizer,
    StateTransitionDetector,
)
from backend.app.modules.m07_7_realtime_tutor.verification import (
    DeviationDetector,
    verify_temporal_action,
)


async def test_event_bus_priority_dedup_and_overflow() -> None:
    """
    Input:
        None.

    Processing:
        1. Publish duplicate event IDs and verify dedup rejects the second.
        2. Fill bounded queue with visual frames and verify an INTERRUPTION event
           preempts them on dequeue.

    Output:
        None: Asserts priority ordering, deduplication, and overflow shedding.

    Edge Cases Considered:
        - Low-priority visual frames are dropped before high-priority control events.
    """
    bus = RealtimeEventBus(max_size=8)
    e_dup = RealtimeEvent(
        event_id="dup_1",
        event_type=EventType.FRAME_CAPTURED,
        session_id="s1",
        occurred_at=1.0,
        received_at=1.0,
        priority=EventPriority.VISUAL_FRAME,
    )
    assert await bus.publish(e_dup) is True
    assert await bus.publish(e_dup) is False

    for i in range(10):
        await bus.publish(
            RealtimeEvent(
                event_id=f"frm_{i}",
                event_type=EventType.FRAME_CAPTURED,
                session_id="s1",
                occurred_at=float(i),
                received_at=float(i),
                priority=EventPriority.VISUAL_FRAME,
            )
        )
    assert bus.dropped_count >= 2

    await bus.publish(
        RealtimeEvent(
            event_id="int_1",
            event_type=EventType.TUTOR_INTERRUPTED,
            session_id="s1",
            occurred_at=11.0,
            received_at=11.0,
            priority=EventPriority.INTERRUPTION,
        )
    )
    first = await bus.dequeue()
    assert first is not None and first.event_id == "int_1"


def test_capability_selection_and_adaptive_sampler() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify unavailable embroidery stitch-tension detector emits explicit limitation.
        2. Verify adaptive sampler triggers immediately on motion and falls back periodically.

    Output:
        None: Asserts honest capability discovery and adaptive sampling.

    Edge Cases Considered:
        - Never pretends missing vocational models are available.
    """
    reg = CapabilityRegistry()
    caps, lims = reg.select_for_requirements(MediaSourceType.CAMERA, ["CONTOUR", "STITCH_QUALITY"])
    assert len(caps) == 1
    assert any("STITCH_QUALITY" in m for m in lims)

    sampler = AdaptiveFrameSampler()
    assert sampler.should_sample(SamplingMode.IDLE, 0.0, 0.5, motion_score=0.2) is False
    assert sampler.should_sample(SamplingMode.IDLE, 0.0, 0.5, motion_score=5.0) is True
    assert sampler.should_sample(SamplingMode.IDLE, 0.0, 3.0, motion_score=0.0) is True


def test_stabilizer_out_of_order_and_transitions() -> None:
    """
    Input:
        None.

    Processing:
        1. Promote stable state `Home` at t=10.
        2. Reject older out-of-order observation at t=5.
        3. Require two consistent ambiguous observations before promoting `Transitions`.
        4. Emit semantic `StateTransition` showing `Home -> Transitions`.

    Output:
        None: Asserts hysteresis debouncing and out-of-order safety.

    Edge Cases Considered:
        - Low-confidence single flicker never triggers a spurious transition.
    """
    stab = StateStabilizer(required_consistent_hits=2, fast_accept_confidence=0.85)
    det = StateTransitionDetector()

    o1 = UniversalObservedState(
        session_id="s1",
        source_id="src1",
        observed_at=10.0,
        semantic_attributes={"active_ui_tab": "Home"},
        observation_confidence=0.9,
    )
    s1, changed1 = stab.update(o1)
    assert changed1 is True and s1 is not None

    o_old = o1.model_copy(
        update={"observed_at": 5.0, "semantic_attributes": {"active_ui_tab": "Insert"}}
    )
    _, changed_old = stab.update(o_old)
    assert changed_old is False

    o_flicker = o1.model_copy(
        update={
            "observed_at": 11.0,
            "semantic_attributes": {"active_ui_tab": "Transitions"},
            "observation_confidence": 0.6,
        }
    )
    _, changed_f1 = stab.update(o_flicker)
    assert changed_f1 is False

    o_confirm = o_flicker.model_copy(update={"observed_at": 12.0})
    s2, changed_f2 = stab.update(o_confirm)
    assert changed_f2 is True and s2 is not None

    trn = det.detect(s1, s2)
    assert trn is not None
    assert trn.changed_attributes["active_ui_tab"] == {
        "previous": "Home",
        "current": "Transitions",
    }


def test_incomplete_excel_action_and_self_correction_cross_skill() -> None:
    """
    Input:
        None.

    Processing:
        1. Simulate Excel learner still typing (`is_motion_active=True`) -> verifies
           engine stays SILENT and does not mark incomplete formula INCORRECT.
        2. Simulate sustained wrong value exceeding grace window -> mistake confirmed.
        3. Simulate learner self-correcting to `=SUM(A1:A5)` -> cancels pending correction
           and advances cleanly.

    Output:
        None: Asserts skill independence and self-correction preservation.

    Edge Cases Considered:
        - Uses zero PowerPoint-specific code paths.
    """
    mgr = ActionLifecycleManager()
    dev_det = DeviationDetector(confirmation_delay_ms=2000.0)
    mem = InterventionMemory()
    sched = InterventionScheduler()
    exp = {"formula_committed": "=SUM(A1:A5)"}

    act = mgr.get_or_create("xl", "enter_sum", "Enter SUM formula", now_ts=1000.0)
    obs_typing = UniversalObservedState(
        session_id="xl",
        source_id="cam",
        observed_at=1.0,
        semantic_attributes={"formula_committed": "=SU"},
    )
    comp_typing = detect_action_completion(exp, obs_typing, act, is_motion_active=True)
    assert comp_typing.lifecycle == ActionLifecycle.IN_PROGRESS
    ver_typing, conf_typing, _ = verify_temporal_action(
        "xl", "enter_sum", exp, obs_typing, comp_typing, dev_det, now_ms=1000.0
    )
    assert ver_typing.verdict == CorrectnessState.NOT_EVALUATED
    assert conf_typing is False
    dec_wait = evaluate_intervention_policy("xl", ver_typing, mem, 1000.0, state_version=1)
    assert dec_wait.should_speak is False
    assert dec_wait.intervention_type == InterventionType.WAIT

    # Sustained wrong value past grace window
    obs_wrong = UniversalObservedState(
        session_id="xl",
        source_id="cam",
        observed_at=2.0,
        semantic_attributes={"formula_committed": "=AVG(A1:A5)"},
    )
    comp_wrong = detect_action_completion(exp, obs_wrong, act, is_motion_active=False)
    verify_temporal_action(
        "xl",
        "enter_sum",
        exp,
        obs_wrong,
        comp_wrong,
        dev_det,
        now_ms=2000.0,
        severity=DeviationSeverity.LOW,
    )
    ver_sustained, conf_sustained, _ = verify_temporal_action(
        "xl",
        "enter_sum",
        exp,
        obs_wrong,
        comp_wrong,
        dev_det,
        now_ms=4500.0,
        severity=DeviationSeverity.LOW,
    )
    assert conf_sustained is True
    dec_corr = evaluate_intervention_policy(
        "xl", ver_sustained, mem, 4500.0, state_version=2, mistake_confirmed=True
    )
    assert dec_corr.intervention_type == InterventionType.CORRECT_MISTAKE
    sched.enqueue(dec_corr)

    # Learner self-corrects -> pending correction cancelled!
    obs_fixed = UniversalObservedState(
        session_id="xl",
        source_id="cam",
        observed_at=5.0,
        semantic_attributes={"formula_committed": "=SUM(A1:A5)"},
    )
    comp_fixed = detect_action_completion(exp, obs_fixed, act, is_motion_active=False)
    ver_fixed, _, self_corr = verify_temporal_action(
        "xl", "enter_sum", exp, obs_fixed, comp_fixed, dev_det, now_ms=5000.0
    )
    assert self_corr is True
    assert ver_fixed.verdict == CorrectnessState.CORRECT
    dec_cancel = evaluate_intervention_policy(
        "xl", ver_fixed, mem, 5000.0, state_version=3, self_corrected=True
    )
    sched.enqueue(dec_cancel)
    assert sched.cancelled_count == 1


def test_barge_in_preemptive_causal_replay_and_metrics() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify barge-in bumps generation ID and invalidates stale audio chunks.
        2. Verify speculative `PreparedResponse` is discarded if conditions mismatch.
        3. Verify `RecordedStreamReplay` exposes zero future frames past `current_ts`.
        4. Verify `evaluate_interventions()` computes honest precision/recall/silence metrics.

    Output:
        None: Asserts full-duplex safety, causal evaluation, and metrics.

    Edge Cases Considered:
        - Ensures sorted causal delivery even when input frames are shuffled.
    """
    tm = TurnManager()
    t_state = tm.get("s1")
    t_state.tutor_speaking = True
    gen_old = t_state.response_generation_id
    gen_new = tm.on_learner_speech_start("s1")
    assert gen_new > gen_old
    assert tm.is_audio_generation_valid("s1", gen_old) is False

    prep_mgr = PreemptiveResponseManager()
    prep_mgr.store(
        PreparedResponse(
            session_id="s1",
            current_step_id="step_1",
            candidate_next_step_id="step_2",
            required_completion_conditions={"active_shape": "triangle"},
            required_state_version=2,
            response_text="Nice triangle!",
            expires_at=5000.0,
        )
    )
    assert prep_mgr.claim_if_valid("s1", "step_1", {"active_shape": "square"}, 2, 1000.0) is None
    assert prep_mgr.wasted_count == 1

    frames = [
        VisualFrame(
            session_id="s1",
            source_id="cam",
            source_type=MediaSourceType.CAMERA,
            sequence_number=2,
            captured_at=3.0,
            received_at=3.0,
            width=640,
            height=480,
        ),
        VisualFrame(
            session_id="s1",
            source_id="cam",
            source_type=MediaSourceType.CAMERA,
            sequence_number=1,
            captured_at=1.0,
            received_at=1.0,
            width=640,
            height=480,
        ),
    ]
    replay = RecordedStreamReplay(frames)
    seen = list(replay.iter_causal_up_to(2.0))
    assert [f.captured_at for f in seen] == [1.0]

    anns = [
        AnnotationSample(
            session_id="s1",
            action_id="a1",
            action_type="OPEN_TAB",
            action_start_timestamp=0.0,
            action_completion_timestamp=10.0,
            should_remain_silent=True,
        ),
        AnnotationSample(
            session_id="s1",
            action_id="a2",
            action_type="FIX_ERROR",
            action_start_timestamp=10.0,
            expected_intervention_type=InterventionType.CORRECT_MISTAKE,
            should_remain_silent=False,
        ),
    ]
    decs = [
        evaluate_intervention_policy(
            "s1",
            verify_temporal_action(
                "s1",
                "step_1",
                {"tab": "Animations"},
                UniversalObservedState(
                    session_id="s1",
                    source_id="src",
                    observed_at=15.0,
                    semantic_attributes={"tab": "Transitions"},
                ),
                detect_action_completion(
                    {"tab": "Animations"},
                    UniversalObservedState(
                        session_id="s1",
                        source_id="src",
                        observed_at=15.0,
                        semantic_attributes={"tab": "Transitions"},
                    ),
                    ActionLifecycleManager().get_or_create("s1", "step_1", "Open tab", 15000.0),
                ),
                DeviationDetector(confirmation_delay_ms=0.0),
                now_ms=15000.0,
            )[0],
            InterventionMemory(),
            now_ms=15000.0,
            state_version=2,
            mistake_confirmed=True,
        )
    ]
    metrics = evaluate_interventions(anns, decs)
    assert metrics["intervention_precision"] == 1.0
    assert metrics["intervention_recall"] == 1.0
    assert metrics["appropriate_silence_rate"] == 1.0
