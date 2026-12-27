"""Integration tests for incremental OCR, caching, camera gating, and provider failure."""

from __future__ import annotations

import numpy as np
import pytest
from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import FreshnessStatus, SourceType
from backend.app.modules.m07_9_perception.incremental_ocr import IncrementalOCREngine
from backend.app.modules.m07_9_perception.ocr_providers import MockOCRProvider
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    OCRRegionResult,
    VisualFrame,
)


@pytest.mark.asyncio
async def test_unchanged_screen_reuses_cache() -> None:
    """
    Input:
        Identical PowerPoint screen frames submitted repeatedly to `IncrementalOCREngine`.

    Processing:
        1. Process initial frame (expects 1 full OCR call).
        2. Submit 4 identical subsequent frames (expects 0 extra OCR calls).

    Output:
        None (asserts `full_ocr_calls == 1` and `skipped_ocr_calls == 4`).

    Edge Cases Considered:
        - Confirms unchanged screens stay `CACHED_VERIFIED` with zero repeated inference.
    """
    cfg = PerceptionConfig(periodic_full_refresh_seconds=60.0)
    provider = MockOCRProvider(
        canned_results=[
            OCRRegionResult(bbox=BoundingBox(x1=10, y1=10, x2=180, y2=40), text="Animations")
        ]
    )
    engine = IncrementalOCREngine(provider, SessionOCRCache(cfg), cfg)
    frame = np.full((360, 640, 3), 245, dtype=np.uint8)

    obs0, regs0 = await engine.process_frame(VisualFrame(session_id="s1", sequence_number=0), frame)
    assert obs0.freshness_status == FreshnessStatus.FRESH
    assert [r.recognized_text for r in regs0] == ["Animations"]

    for seq in range(1, 5):
        obs, regs = await engine.process_frame(
            VisualFrame(session_id="s1", sequence_number=seq), frame
        )
        assert obs.freshness_status == FreshnessStatus.CACHED_VERIFIED
        assert [r.recognized_text for r in regs] == ["Animations"]

    assert engine.full_ocr_calls == 1
    assert engine.skipped_ocr_calls == 4
    assert provider.call_count == 1


@pytest.mark.asyncio
async def test_partial_change_runs_region_ocr_and_source_switch_invalidates() -> None:
    """
    Input:
        Initial frame, partially edited frame, and source-switched frame.

    Processing:
        1. Process initial frame (full OCR).
        2. Modify a small toolbar region (expects incremental region OCR only).
        3. Increment `source_generation` (expects full invalidation and fresh OCR).

    Output:
        None (asserts incremental call count and source-generation isolation).

    Edge Cases Considered:
        - Ensures old window OCR never leaks across source switches.
    """
    cfg = PerceptionConfig(periodic_full_refresh_seconds=60.0)
    provider = MockOCRProvider(
        canned_results=[
            OCRRegionResult(bbox=BoundingBox(x1=20, y1=20, x2=200, y2=60), text="Home"),
            OCRRegionResult(bbox=BoundingBox(x1=300, y1=20, x2=480, y2=60), text="Fade"),
        ]
    )
    engine = IncrementalOCREngine(provider, SessionOCRCache(cfg), cfg)
    base = np.full((360, 640, 3), 245, dtype=np.uint8)
    await engine.process_frame(
        VisualFrame(session_id="s1", source_id="ppt", source_generation=1, sequence_number=0), base
    )

    partial = base.copy()
    partial[25:65, 310:470] = 30
    obs_p, _ = await engine.process_frame(
        VisualFrame(session_id="s1", source_id="ppt", source_generation=1, sequence_number=1),
        partial,
    )
    assert engine.region_ocr_calls == 1
    assert "INCREMENTAL_REGIONS" in obs_p.observed_features["ocr_mode"]

    await engine.process_frame(
        VisualFrame(session_id="s1", source_id="ide", source_generation=2, sequence_number=2),
        partial,
    )
    assert engine.full_ocr_calls == 2


@pytest.mark.asyncio
async def test_camera_without_text_skips_ocr_and_provider_failure_is_explicit() -> None:
    """
    Input:
        Blank physical camera frame plus a failing OCR provider.

    Processing:
        1. Process blank camera frame (`DESKTOP_CAMERA`) with no text signal.
        2. Verify OCR invocation is skipped honestly.
        3. Process screen frame with `should_fail=True` provider.
        4. Confirm explicit `UNAVAILABLE` status and zero fabricated text.

    Output:
        None (asserts camera gating and explicit failure contract).

    Edge Cases Considered:
        - Never silently substitutes mock text when real OCR fails.
    """
    cfg = PerceptionConfig()
    cam_provider = MockOCRProvider(canned_results=[])
    cam_engine = IncrementalOCREngine(cam_provider, SessionOCRCache(cfg), cfg)
    blank = np.full((240, 320, 3), 180, dtype=np.uint8)
    cam_obs, cam_regs = await cam_engine.process_frame(
        VisualFrame(session_id="cam1", source_type=SourceType.MOBILE_CAMERA),
        blank,
    )
    assert cam_provider.call_count == 0
    assert cam_regs == []
    assert cam_obs.observed_features["ocr_mode"] == "SKIPPED_NO_TEXT_SIGNAL"

    fail_engine = IncrementalOCREngine(
        MockOCRProvider(should_fail=True), SessionOCRCache(cfg), cfg
    )
    fail_obs, fail_regs = await fail_engine.process_frame(
        VisualFrame(session_id="f1", source_type=SourceType.DESKTOP_SCREEN),
        blank,
    )
    assert fail_obs.freshness_status == FreshnessStatus.UNAVAILABLE
    assert fail_regs == []
    assert fail_obs.observed_features["visible_text"] == []
