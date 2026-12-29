"""Unit tests for HV-026 (sentence-boundary splitting) and HV-027 (target_confident gate)."""

from __future__ import annotations

from backend.app.modules.m07_8_live_conversation.streaming_segmenter import (
    split_sentences,
    trim_to_sentence_boundary,
)
from backend.app.modules.m12_checkpoint3.pedagogy import parse_pedagogical_output


def test_trim_to_sentence_boundary_drops_cut_tail_only_when_truncated() -> None:
    text = "पहले Home टैब खोलें। फिर Insert पर क्लि"
    assert trim_to_sentence_boundary(text, truncated=True) == "पहले Home टैब खोलें।"


def test_trim_to_sentence_boundary_keeps_valid_unpunctuated_final_sentence() -> None:
    text = "पहले Home टैब खोलें। फिर Insert पर क्लिक करें"
    assert trim_to_sentence_boundary(text, truncated=False) == text


def test_trim_to_sentence_boundary_preserves_complete_sentences() -> None:
    text = "First open the Home tab. Then click Bold."
    assert trim_to_sentence_boundary(text) == text
    assert split_sentences(text) == ["First open the Home tab.", "Then click Bold."]


def test_trim_to_sentence_boundary_keeps_single_short_clause() -> None:
    text = "Open the ribbon"
    assert trim_to_sentence_boundary(text) == "Open the ribbon"


def test_parse_pedagogical_output_suppresses_boxes_when_target_not_confident() -> None:
    id_map = {
        "B1": {"text": "Home", "nx1": 0.1, "ny1": 0.1, "nx2": 0.2, "ny2": 0.2},
    }
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        '{"speech":"Home टैब देखें।","needs_screen":true,"target_confident":false,"target_ids":["B1"]}'
    )
    decision = parse_pedagogical_output(raw, id_map)
    assert decision.target_confident is False
    assert decision.selected_boxes == []
    assert decision.snap_status == "MISS"


def test_parse_pedagogical_output_allows_boxes_when_target_confident() -> None:
    id_map = {
        "B1": {"text": "Home", "nx1": 0.1, "ny1": 0.1, "nx2": 0.2, "ny2": 0.2},
    }
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        '{"speech":"Home टैब पर क्लिक करें।","needs_screen":true,"target_confident":true,"target_ids":["B1"]}'
    )
    decision = parse_pedagogical_output(raw, id_map)
    assert decision.target_confident is True
    assert len(decision.selected_boxes) == 1


def test_stream_parser_suppresses_duplicate_plaintext_and_jsonl_speech() -> None:
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        IncrementalTutorStreamParser,
    )

    parser = IncrementalTutorStreamParser()
    raw = (
        "REPLY_LANG: hi-IN | STYLE: native | LOCK: KEEP\n"
        "हाँ, मेरी आवाज़ सुनाई दे रही है।\n"
        '{"speech":"हाँ, मेरी आवाज़ सुनाई दे रही है।","needs_screen":false,"target_confident":false,"target_ids":[]}\n'
    )
    events = parser.feed(raw)
    events.extend(parser.flush())
    assert len(events) == 1
    assert events[0].say_text == "हाँ, मेरी आवाज़ सुनाई दे रही है।"


def test_stream_parser_suppresses_combined_jsonl_repeat_of_plaintext() -> None:
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        IncrementalTutorStreamParser,
    )

    parser = IncrementalTutorStreamParser()
    raw = (
        "REPLY_LANG: en-IN | STYLE: english | LOCK: KEEP\n"
        'The left toolbar shows "Add a heading" and "Add a subheading" right there on the screen.\n'
        'Please click on "Add a heading" now so a text box appears on the canvas.\n'
        '{"speech":"The left toolbar shows Add a heading and Add a subheading. Please click Add a heading now so a text box appears on the canvas.","needs_screen":true,"target_confident":false,"target_ids":["B5"]}\n'
    )
    events = parser.feed(raw)
    events.extend(parser.flush())
    assert len(events) == 2
    assert "Add a heading" in events[0].say_text


def test_validate_grounding_box_contract_for_gpu_direct() -> None:
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        validate_grounding_box,
    )

    # Valid box on matching current frame passes.
    assert (
        validate_grounding_box(
            [0.10, 0.20, 0.30, 0.28],
            "GEMMA_GPU_DIRECT",
            label="Insert",
            frame_hash="abc123",
            expected_frame_hash="abc123",
        )
        == "GROUNDED"
    )
    # Stale frame is rejected.
    assert (
        validate_grounding_box(
            [0.10, 0.20, 0.30, 0.28],
            "GEMMA_GPU_DIRECT",
            label="Insert",
            frame_hash="old_hash",
            expected_frame_hash="new_hash",
        )
        == "STALE_OBSERVATION"
    )
    # Inverted or out-of-range coordinates are rejected.
    assert (
        validate_grounding_box([0.5, 0.2, 0.3, 0.4], "GEMMA_GPU_DIRECT", label="Insert")
        == "INVALID_COORDINATES"
    )
    assert (
        validate_grounding_box([0.1, 0.2, 1.4, 0.4], "GEMMA_GPU_DIRECT", label="Insert")
        == "INVALID_COORDINATES"
    )
    # NONE source is rejected.
    assert validate_grounding_box([0.1, 0.2, 0.3, 0.4], "NONE", label="Insert") != "GROUNDED"


def test_prune_live_caches_enforces_cap_and_ttl() -> None:
    import time
    from backend.app.modules.m07_5_demo import router as demo_router

    demo_router._PREFETCH_CACHE.clear()
    demo_router._PREFETCH_LUMA.clear()
    demo_router._LAST_ANNOTATED_TARGET.clear()
    demo_router._PLAYBACK_ACKS.clear()

    # Expired entry is evicted along with matching luma.
    old_ts = time.monotonic() - (demo_router._PREFETCH_EVICT_AGE_S + 10.0)
    demo_router._PREFETCH_CACHE["expired_s"] = (old_ts, "h0", "", {}, "")
    demo_router._PREFETCH_LUMA["expired_s"] = [0.0]

    # Insert more than cap.
    cap = demo_router._MAX_LIVE_CACHE_ENTRIES
    now_ts = time.monotonic()
    for i in range(cap + 10):
        sid = f"s_{i}"
        demo_router._PREFETCH_CACHE[sid] = (now_ts, f"h{i}", "", {}, "")
        demo_router._PREFETCH_LUMA[sid] = [float(i)]
        demo_router._LAST_ANNOTATED_TARGET[sid] = {"label": f"L{i}", "frame_hash": f"h{i}", "anns": []}
        demo_router._PLAYBACK_ACKS[sid] = {"turn_id": "1", "seq": i, "status": "playback_completed"}

    demo_router._prune_live_caches()

    assert "expired_s" not in demo_router._PREFETCH_CACHE
    assert "expired_s" not in demo_router._PREFETCH_LUMA
    assert len(demo_router._PREFETCH_CACHE) == cap
    assert len(demo_router._PREFETCH_LUMA) == cap
    assert len(demo_router._LAST_ANNOTATED_TARGET) == cap
    assert len(demo_router._PLAYBACK_ACKS) == cap
    # Oldest entries evicted; newest retained.
    assert "s_0" not in demo_router._PREFETCH_CACHE
    assert f"s_{cap + 9}" in demo_router._PREFETCH_CACHE

    # Clean up test entries.
    demo_router._PREFETCH_CACHE.clear()
    demo_router._PREFETCH_LUMA.clear()
    demo_router._LAST_ANNOTATED_TARGET.clear()
    demo_router._PLAYBACK_ACKS.clear()


def test_cleanup_live_session_state_removes_only_target_session() -> None:
    import time
    from backend.app.modules.m07_5_demo import router as demo_router

    demo_router._PREFETCH_CACHE.clear()
    demo_router._PREFETCH_LUMA.clear()
    demo_router._LAST_ANNOTATED_TARGET.clear()
    demo_router._PLAYBACK_ACKS.clear()

    now_ts = time.monotonic()
    for sid in ("stop_me", "keep_me"):
        demo_router._PREFETCH_CACHE[sid] = (now_ts, "h", "snap", {}, "")
        demo_router._PREFETCH_LUMA[sid] = [0.5]
        demo_router._LAST_ANNOTATED_TARGET[sid] = {"label": "Text", "frame_hash": "h", "anns": []}
        demo_router._PLAYBACK_ACKS[sid] = {"turn_id": "1", "seq": 1, "status": "playback_completed"}
        demo_router._STT_WS_SESSIONS.add(sid)

    demo_router.cleanup_live_session_state("stop_me")

    assert "stop_me" not in demo_router._PREFETCH_CACHE
    assert "stop_me" not in demo_router._PREFETCH_LUMA
    assert "stop_me" not in demo_router._LAST_ANNOTATED_TARGET
    assert "stop_me" not in demo_router._PLAYBACK_ACKS
    assert "stop_me" not in demo_router._STT_WS_SESSIONS
    assert "keep_me" in demo_router._PREFETCH_CACHE
    assert "keep_me" in demo_router._LAST_ANNOTATED_TARGET
    assert "keep_me" in demo_router._STT_WS_SESSIONS

    demo_router.cleanup_live_session_state("keep_me")


def test_bound_retrieval_cache_enforces_fifo_cap() -> None:
    from backend.app.modules.m12_checkpoint3 import live_retrieval

    cache: dict[str, object] = {}
    cap = live_retrieval._MAX_RETRIEVAL_CACHE_ENTRIES
    for i in range(cap + 15):
        cache[f"k_{i}"] = object()
        live_retrieval._bound_retrieval_cache(cache)

    assert len(cache) == cap
    assert "k_0" not in cache
    assert f"k_{cap + 14}" in cache


def test_prune_live_caches_protects_active_delivery_and_inflight_task() -> None:
    import asyncio
    import time
    from backend.app.modules.m07_5_demo import router as demo_router

    async def _run() -> None:
        demo_router._PREFETCH_CACHE.clear()
        demo_router._PREFETCH_LUMA.clear()
        demo_router._LAST_ANNOTATED_TARGET.clear()
        demo_router._PLAYBACK_ACKS.clear()
        demo_router._PREFETCH_TASKS.clear()
        demo_router._STREAM_DELIVERY.clear()

        old_ts = time.monotonic() - (demo_router._PREFETCH_EVICT_AGE_S + 100.0)
        # Protected via active _STREAM_DELIVERY
        demo_router._PREFETCH_CACHE["active_play"] = (old_ts, "h", "snap", {}, "")
        demo_router._STREAM_DELIVERY[("active_play", 1)] = {"phrases": {}, "played": set(), "interrupted": False}
        # Protected via in-flight _PREFETCH_TASKS
        demo_router._PREFETCH_CACHE["active_task"] = (old_ts, "h2", "snap", {}, "")
        blocker = asyncio.create_task(asyncio.sleep(10.0))
        demo_router._PREFETCH_TASKS["active_task"] = blocker
        # Unprotected expired entry
        demo_router._PREFETCH_CACHE["idle_old"] = (old_ts, "h3", "snap", {}, "")

        now_ts = time.monotonic()
        for i in range(demo_router._MAX_LIVE_CACHE_ENTRIES + 5):
            demo_router._PREFETCH_CACHE[f"fill_{i}"] = (now_ts, f"hf{i}", "", {}, "")

        demo_router._prune_live_caches()

        assert "active_play" in demo_router._PREFETCH_CACHE
        assert "active_task" in demo_router._PREFETCH_CACHE
        assert "idle_old" not in demo_router._PREFETCH_CACHE

        # Clean up via async helper and verify task was cancelled & awaited.
        await demo_router.cleanup_live_session_state_async("active_task")
        assert blocker.done() and blocker.cancelled()
        assert "active_task" not in demo_router._PREFETCH_TASKS

        await demo_router.cleanup_live_session_state_async("active_play")
        assert ("active_play", 1) not in demo_router._STREAM_DELIVERY
        demo_router._PREFETCH_CACHE.clear()

    asyncio.run(_run())


def test_cleanup_live_session_state_async_closes_ws_and_cancels_timer() -> None:
    import asyncio
    from backend.app.modules.m07_5_demo import router as demo_router

    class _FakeWS:
        def __init__(self) -> None:
            self.closed = False

        async def close(self) -> None:
            self.closed = True

    class _FakeTimer:
        def __init__(self) -> None:
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

    async def _run() -> None:
        ws = _FakeWS()
        timer = _FakeTimer()
        demo_router._STT_WS_CONNS["ws_sess"] = ws  # type: ignore[assignment]
        demo_router._STT_WS_SESSIONS.add("ws_sess")
        demo_router._STREAM_DELIVERY[("ws_sess", 7)] = {"expiry": timer}

        await demo_router.cleanup_live_session_state_async("ws_sess")

        assert ws.closed is True
        assert timer.cancelled is True
        assert "ws_sess" not in demo_router._STT_WS_CONNS
        assert "ws_sess" not in demo_router._STT_WS_SESSIONS
        assert ("ws_sess", 7) not in demo_router._STREAM_DELIVERY

    asyncio.run(_run())



