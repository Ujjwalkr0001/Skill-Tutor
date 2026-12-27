"""Integration tests for async perception workers, backpressure, and stale rejection."""

from __future__ import annotations

import asyncio
import time

import numpy as np
import pytest
from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import FreshnessStatus, ObservationType
from backend.app.modules.m07_9_perception.incremental_ocr import IncrementalOCREngine
from backend.app.modules.m07_9_perception.ocr_providers import MockOCRProvider
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    FreshObservation,
    OCRRegionResult,
    VisualFrame,
)
from backend.app.modules.m07_9_perception.service import AdaptivePerceptionService
from backend.app.modules.m07_9_perception.state import ObservedStateAggregator
from backend.app.modules.m07_9_perception.workers import AsyncPerceptionPipeline


@pytest.mark.asyncio
async def test_stale_ocr_result_rejected_and_source_switch_clears_state() -> None:
    """
    Input:
        Newer sequence observation followed by delayed older observation, then source switch.

    Processing:
        1. Apply sequence 5 for source `ppt` generation 1.
        2. Apply delayed sequence 3 for same generation (must be rejected).
        3. Apply sequence 0 for source `excel` generation 2 (must clear `ppt` state).

    Output:
        None (asserts `rejected_stale_count` and clean source replacement).

    Edge Cases Considered:
        - Delayed OCR never overwrites newer valid state.
    """
    agg = ObservedStateAggregator(PerceptionConfig())
    now = time.time()

    newer = FreshObservation(
        session_id="s1",
        source_id="ppt",
        source_generation=1,
        frame_id="f5",
        sequence_number=5,
        observation_type=ObservationType.OCR_TEXT,
        captured_at=now,
        provider_name="test",
        observed_features={"visible_text": ["Animations"]},
        freshness_status=FreshnessStatus.FRESH,
    )
    st1, ok1 = agg.apply_observation(newer, now_s=now)
    assert ok1 is True
    assert st1.visible_text == ["Animations"]

    delayed = newer.model_copy(
        update={
            "frame_id": "f3",
            "sequence_number": 3,
            "observed_features": {"visible_text": ["Home"]},
        }
    )
    st2, ok2 = agg.apply_observation(delayed, now_s=now)
    assert ok2 is False
    assert st2.visible_text == ["Animations"]
    assert st2.rejected_stale_count == 1

    switched = newer.model_copy(
        update={
            "source_id": "excel",
            "source_generation": 2,
            "frame_id": "f0",
            "sequence_number": 0,
            "observed_features": {"visible_text": ["=SUM(A1:A5)"]},
        }
    )
    st3, ok3 = agg.apply_observation(switched, now_s=now)
    assert ok3 is True
    assert st3.source_id == "excel"
    assert st3.visible_text == ["=SUM(A1:A5)"]


@pytest.mark.asyncio
async def test_voice_question_answers_without_waiting_for_slow_ocr() -> None:
    """
    Input:
        Async perception worker running a slow simulated OCR task (0.2s).

    Processing:
        1. Start background worker and submit burst of 5 frames (tests backpressure).
        2. Immediately route a conceptual voice question while OCR is active.
        3. Verify voice routing completes instantaneously with `must_wait_for_ocr=False`.
        4. Stop worker cleanly and confirm stale frames were dropped.

    Output:
        None (asserts non-blocking voice responsiveness and frame drops).

    Edge Cases Considered:
        - Confirms OCR inference does not freeze voice question handling.
    """
    cfg = PerceptionConfig(max_pending_frames=2)
    provider = MockOCRProvider(
        canned_results=[
            OCRRegionResult(bbox=BoundingBox(x1=0, y1=0, x2=100, y2=40), text="Fade")
        ],
        delay_seconds=0.12,
    )
    service = AdaptivePerceptionService(config=cfg, provider=provider)
    engine = IncrementalOCREngine(provider, SessionOCRCache(cfg), cfg)
    pipeline = AsyncPerceptionPipeline(engine, service.aggregator, cfg)
    await pipeline.start()

    arr = np.full((120, 200, 3), 240, dtype=np.uint8)
    for seq in range(5):
        pipeline.submit_frame(VisualFrame(session_id="s1", sequence_number=seq), arr)

    t0 = time.perf_counter()
    decision = service.route_voice_question("s1", "What is animation?")
    route_ms = (time.perf_counter() - t0) * 1000
    assert decision.must_wait_for_ocr is False
    assert route_ms < 25.0

    await asyncio.sleep(0.05)
    await pipeline.stop()
    assert pipeline.telemetry()["dropped_frames"] >= 1
