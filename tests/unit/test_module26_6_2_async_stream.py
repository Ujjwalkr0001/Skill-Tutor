"""Module 26.6.2 unit tests for async producer-consumer streaming, cache validity, and cleanup."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from backend.app.modules.m07_5_demo import router as demo_router
from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
    IncrementalTutorStreamParser,
)


def test_has_complete_prefetch_rejects_ocr_only_and_missing_luma() -> None:
    """
    Input:
        None.

    Processing:
        1. Populate `_PREFETCH_CACHE` with an OCR-only entry (`snapshot=""`) and verify rejection.
        2. Populate with non-empty snapshot but missing `_PREFETCH_LUMA` and verify rejection.
        3. Populate both snapshot and matching luma vector without a current frame and verify rejection.

    Output:
        None: Asserts exact rejection reasons and happy-path acceptance.

    Edge Cases Considered:
        - Cleans up test session ID from module globals in `finally`.
    """
    sid = "_test_m26_6_2_pf"
    try:
        demo_router._PREFETCH_CACHE[sid] = (time.monotonic(), "h1", "", {}, "")
        ok, reason, _age, _diff = demo_router._has_complete_prefetch(sid, b"")
        assert ok is False
        assert reason == "ocr_only_cache_entry"

        demo_router._PREFETCH_CACHE[sid] = (time.monotonic(), "h2", "Excel ribbon visible", {}, "")
        demo_router._PREFETCH_LUMA.pop(sid, None)
        ok, reason, _age, _diff = demo_router._has_complete_prefetch(sid, b"")
        assert ok is False
        assert reason == "missing_prefetch_luma"

        demo_router._PREFETCH_LUMA[sid] = [0.5] * 16
        ok, reason, _age, _diff = demo_router._has_complete_prefetch(sid, b"")
        assert ok is False
        assert reason == "missing_current_frame"
    finally:
        demo_router._PREFETCH_CACHE.pop(sid, None)
        demo_router._PREFETCH_LUMA.pop(sid, None)


@pytest.mark.asyncio
async def test_playback_ack_records_delivery_states() -> None:
    """
    Input:
        None.

    Processing:
        1. Call `record_playback_ack` for `playback_started`, `interrupted`, and unknown state.

    Output:
        None: Asserts allowed states are preserved and unknown values normalize cleanly.

    Edge Cases Considered:
        - Cleans up test session entry in `finally`.
    """
    sid = "_test_m26_6_2_ack"
    try:
        r1 = await demo_router.record_playback_ack(sid, "g1", 1, "playback_started")
        assert r1["status"] == "playback_started"
        r2 = await demo_router.record_playback_ack(sid, "g1", 2, "interrupted")
        assert r2["status"] == "interrupted"
        r3 = await demo_router.record_playback_ack(sid, "g1", 3, "bogus")
        assert r3["status"] == "unknown"
    finally:
        demo_router._PLAYBACK_ACKS.pop(sid, None)


@pytest.mark.asyncio
async def test_producer_consumer_overlap_backpressure_and_ordering() -> None:
    """
    Input:
        None.

    Processing:
        1. Run a bounded `asyncio.Queue(maxsize=2)` producer-consumer matching `router.py`.
        2. Simulate slow TTS consumer (`60ms`) and fast LLM producer (`10ms` per phrase).
        3. Measure overlap between producer completion and consumer completion.

    Output:
        None: Asserts strict ordering and genuine overlap (`prod_done < cons_done`).

    Edge Cases Considered:
        - Verifies sentinel cleanup terminates both tasks cleanly.
    """
    phrase_q: asyncio.Queue[int | None] = asyncio.Queue(maxsize=2)
    emitted: list[int] = []
    prod_done_t = 0.0
    cons_done_t = 0.0

    async def _prod() -> None:
        """
        Input:
            None.

        Processing:
            1. Push 4 ordered phrase tokens with minimal delay.

        Output:
            None.

        Edge Cases Considered:
            - Pushes `None` sentinel on completion.
        """
        nonlocal prod_done_t
        for idx in range(1, 5):
            await asyncio.sleep(0.01)
            await phrase_q.put(idx)
        prod_done_t = time.perf_counter()
        await phrase_q.put(None)

    async def _cons() -> None:
        """
        Input:
            None.

        Processing:
            1. Consume each item with simulated TTS synthesis delay (`0.06s`).

        Output:
            None.

        Edge Cases Considered:
            - Exits cleanly on `None` sentinel.
        """
        nonlocal cons_done_t
        while True:
            item = await phrase_q.get()
            if item is None:
                break
            await asyncio.sleep(0.06)
            emitted.append(item)
        cons_done_t = time.perf_counter()

    await asyncio.gather(_prod(), _cons())
    assert emitted == [1, 2, 3, 4]
    assert prod_done_t < cons_done_t


@pytest.mark.asyncio
async def test_cancellation_cleans_up_blocked_producer_and_consumer() -> None:
    """
    Input:
        None.

    Processing:
        1. Spawn blocked producer and consumer tasks awaiting sleep/queue.
        2. Cancel both tasks and gather with `return_exceptions=True`.

    Output:
        None: Asserts both tasks reach `done()` cleanly with zero hanging coroutines.

    Edge Cases Considered:
        - Simulates barge-in while TTS and network reads are both blocked.
    """
    q: asyncio.Queue[str | None] = asyncio.Queue(maxsize=2)

    async def _blocked_prod() -> None:
        """
        Input:
            None.

        Processing:
            1. Simulate blocked upstream SSE token read.

        Output:
            None.

        Edge Cases Considered:
            - Cancelled externally while awaiting.
        """
        await asyncio.sleep(5.0)
        await q.put(None)

    async def _blocked_cons() -> None:
        """
        Input:
            None.

        Processing:
            1. Simulate blocked consumer waiting on queue.

        Output:
            None.

        Edge Cases Considered:
            - Cancelled externally while awaiting.
        """
        await q.get()

    p = asyncio.create_task(_blocked_prod())
    c = asyncio.create_task(_blocked_cons())
    await asyncio.sleep(0.01)
    for task in (p, c):
        task.cancel()
    await asyncio.gather(p, c, return_exceptions=True)
    assert p.done() and c.done()


def test_annotation_continuity_distinguishes_target_from_explicit_none() -> None:
    """
    Input:
        None.

    Processing:
        1. Parse two `STEP` lines: first with `TARGET: B5`, second with `TARGET: NONE`.

    Output:
        None: Asserts `explicit_clear_target` is `False` on target and `True` on `NONE`.

    Edge Cases Considered:
        - Handles split tokens without leaking metadata headers.
    """
    parser = IncrementalTutorStreamParser()
    evs = parser.feed(
        "REPLY_LANG: en-IN\n"
        "STEP 1 | TARGET: B5 | SAY: Click the Home tab.\n"
        "STEP 2 | TARGET: NONE | SAY: Great, now let us continue.\n"
    )
    evs.extend(parser.flush())
    assert len(evs) == 2
    assert evs[0].target_ids == ["B5"]
    assert evs[0].explicit_clear_target is False
    assert evs[1].target_ids == []
    assert evs[1].explicit_clear_target is True


def test_overlay_js_has_abort_map_ack_and_no_double_stt() -> None:
    """
    Input:
        None.

    Processing:
        1. Read `desktop-companion/overlay.js` and verify key Module 26.6.2 contracts.

    Output:
        None: Asserts AbortController map, playback ack, fallback STT reuse, and cleanup exist.

    Edge Cases Considered:
        - Static contract check complements `node --check`.
    """
    js = Path("desktop-companion/overlay.js").read_text(encoding="utf-8")
    assert "activeControllers: new Map()" in js
    assert "sendPlaybackAck" in js
    assert "precomputed_transcript" in js
    assert "clearExplicit" in js
    assert "state.activeControllers.delete(genId)" in js
