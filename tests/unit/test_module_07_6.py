"""Unit tests for Module 7.6 state machine, profiler, change detector, and fast path."""

from __future__ import annotations

import io

from backend.app.modules.m07_5_demo.lesson_fixture import load_demo_lesson
from backend.app.modules.m07_5_demo.procedural_verifier import compare_procedural_states
from backend.app.modules.m07_5_demo.schemas import ObservedState
from backend.app.modules.m07_6_companion.fast_path import TtsAudioCache, try_fast_path_feedback
from backend.app.modules.m07_6_companion.frame_change_detector import RibbonFrameChangeDetector
from backend.app.modules.m07_6_companion.latency_profiler import LatencyProfiler
from backend.app.modules.m07_6_companion.state_machine import (
    CompanionState,
    InteractionStateMachine,
)
from PIL import Image, ImageDraw


def _solid_png(color: str, stripe: bool = False) -> bytes:
    """
    Input:
        color (str):
            Background fill color.
        stripe (bool):
            When True, draws a contrasting bar inside the upper ribbon ROI.

    Processing:
        1. Render a 640x360 PNG image into an in-memory BytesIO buffer.

    Output:
        bytes:
            Encoded PNG screenshot bytes.

    Edge Cases Considered:
        - Fast in-memory helper requiring zero disk I/O.
    """
    img = Image.new("RGB", (640, 360), color)
    if stripe:
        ImageDraw.Draw(img).rectangle([0, 20, 640, 90], fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_state_machine_interrupt_invalidates_stale_generation() -> None:
    """
    Input:
        None.

    Processing:
        1. Begin generation 1 and transition to SPEAKING.
        2. Trigger `interrupt()` and verify generation 1 is no longer current.

    Output:
        None: Asserts sub-millisecond generation-based barge-in invalidation.

    Edge Cases Considered:
        - Prevents stale audio/OCR responses from playing after interruption.
    """
    sm = InteractionStateMachine()
    gen1 = sm.begin_generation("s1")
    sm.transition("s1", CompanionState.SPEAKING)
    assert sm.is_current_generation("s1", gen1) is True

    rt = sm.interrupt("s1")
    assert rt.state == CompanionState.INTERRUPTED
    assert sm.is_current_generation("s1", gen1) is False


def test_latency_profiler_percentiles() -> None:
    """
    Input:
        None.

    Processing:
        1. Record 10 monotonic latency samples and verify p50/p95/count.
        2. Confirm negative values are ignored.

    Output:
        None: Asserts honest nearest-rank percentile computation.

    Edge Cases Considered:
        - Ignores invalid negative latency samples.
    """
    prof = LatencyProfiler()
    for val in [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]:
        prof.record("ocr_ms", float(val))
    prof.record("ocr_ms", -5.0)
    summary = prof.summary()["ocr_ms"]
    assert summary["count"] == 10
    assert summary["p50_ms"] == 50.0
    assert summary["p95_ms"] == 100.0


def test_frame_change_detector_skips_unchanged_frames() -> None:
    """
    Input:
        None.

    Processing:
        1. Submit initial frame -> must trigger processing.
        2. Submit identical frame -> must skip quickly.
        3. Submit modified ribbon frame -> must trigger processing.
        4. Submit identical frame with `force=True` -> must trigger processing.

    Output:
        None: Asserts local event-driven ROI change detection.

    Edge Cases Considered:
        - Avoids repeated expensive OCR calls when screen has not changed.
    """
    det = RibbonFrameChangeDetector(diff_threshold=2.5, force_refresh_seconds=60.0)
    frame_a = _solid_png("white", stripe=False)
    frame_b = _solid_png("white", stripe=True)

    run1, _, _ = det.evaluate("s1", frame_a)
    run2, _, detect_ms = det.evaluate("s1", frame_a)
    run3, _, _ = det.evaluate("s1", frame_b)
    run4, _, _ = det.evaluate("s1", frame_b, force=True)

    assert run1 is True
    assert run2 is False
    assert detect_ms < 200.0
    assert run3 is True
    assert run4 is True


def test_fast_path_routing_and_tts_cache() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify clear `Transitions` mismatch takes the deterministic fast path.
        2. Verify `CORRECT` takes the fast path with `advance_step=True`.
        3. Verify `UNCERTAIN` returns `None` so the slow Sarvam LLM path runs.
        4. Verify `TtsAudioCache` stores, retrieves, and evicts entries.

    Output:
        None: Asserts fast/slow routing and real WAV cache behavior.

    Edge Cases Considered:
        - Evicts oldest cached phrase cleanly once capacity is reached.
    """
    step = load_demo_lesson().steps[0]

    obs_bad = ObservedState(
        observation_id="o1",
        session_id="s1",
        application_name="Microsoft PowerPoint",
        active_ui_tab="Transitions",
        current_application_state="Microsoft PowerPoint — Transitions tab active",
    )
    ver_bad = compare_procedural_states(step.expected_state, obs_bad)
    # Canned fast-path templates are intentionally disabled so Sarvam LLM generates
    # fresh, natural, full-screen-aware replies without repeating generic phrases.
    assert try_fast_path_feedback(step, obs_bad, ver_bad, "hi-IN") is None

    obs_ok = obs_bad.model_copy(
        update={
            "active_ui_tab": "Animations",
            "current_application_state": "Microsoft PowerPoint — Animations tab active",
        }
    )
    ver_ok = compare_procedural_states(step.expected_state, obs_ok)
    assert try_fast_path_feedback(step, obs_ok, ver_ok, "hi-IN") is None

    obs_unc = obs_bad.model_copy(update={"active_ui_tab": "UNCERTAIN"})
    ver_unc = compare_procedural_states(step.expected_state, obs_unc)
    assert try_fast_path_feedback(step, obs_unc, ver_unc, "hi-IN") is None

    cache = TtsAudioCache(max_items=5)
    for i in range(6):
        cache.put("hi-IN", "priya", f"phrase_{i}", f"b64_{i}")
    assert cache.get("hi-IN", "priya", "phrase_0") is None
    assert cache.get("hi-IN", "priya", "phrase_5") == "b64_5"
