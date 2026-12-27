"""Reproducible replay benchmarks evaluating Module 7.9 perception baselines."""

from __future__ import annotations

import time

import cv2
import numpy as np
import pytest
from backend.app.modules.m07_9_perception.change_detection import detect_changed_regions
from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import SourceType
from backend.app.modules.m07_9_perception.incremental_ocr import IncrementalOCREngine
from backend.app.modules.m07_9_perception.ocr_providers import MockOCRProvider
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    OCRRegionResult,
    VisualFrame,
)


def _build_replay_frames() -> list[tuple[str, SourceType, np.ndarray]]:
    """
    Input:
        None.

    Processing:
        1. Build deterministic replay frames covering unchanged screen, cursor movement,
           partial toolbar change, window switch, and blank camera frame.

    Output:
        list[tuple[str, SourceType, np.ndarray]]:
            Named replay frame sequence.

    Edge Cases Considered:
        - Synthetic frames make CI evaluation deterministic and privacy-safe.
    """
    base = np.full((360, 640, 3), 245, dtype=np.uint8)
    cv2.putText(
        base,
        "Home Insert Animations",
        (20, 36),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (0, 0, 0),
        2,
    )

    cursor = base.copy()
    cursor[200:212, 200:212] = 0

    tab_change = base.copy()
    cv2.rectangle(tab_change, (20, 50), (300, 110), (220, 220, 255), -1)
    cv2.putText(tab_change, "Fade Fly In", (30, 88), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)

    blank_cam = np.full((240, 320, 3), 175, dtype=np.uint8)

    return [
        ("ppt_initial", SourceType.DESKTOP_SCREEN, base),
        ("ppt_unchanged_1", SourceType.DESKTOP_SCREEN, base.copy()),
        ("ppt_unchanged_2", SourceType.DESKTOP_SCREEN, base.copy()),
        ("ppt_cursor_only", SourceType.DESKTOP_SCREEN, cursor),
        ("ppt_tab_change", SourceType.DESKTOP_SCREEN, tab_change),
        ("cam_no_text", SourceType.MOBILE_CAMERA, blank_cam),
    ]


@pytest.mark.asyncio
async def test_replay_benchmark_invocation_reduction_and_diff_latency() -> None:
    """
    Input:
        Deterministic 6-frame replay covering screen, cursor, tab edit, and camera frames.

    Processing:
        1. Measure `detect_changed_regions` latency across frames.
        2. Run `IncrementalOCREngine` with deterministic mock provider.
        3. Assert OCR invocation reduction >= 50% vs running OCR on every frame.

    Output:
        None (asserts latency budget and invocation reduction).

    Edge Cases Considered:
        - Clearly measures cache hit behavior without requiring network or GPU.
    """
    cfg = PerceptionConfig(periodic_full_refresh_seconds=60.0, max_cursor_area_px=600)
    provider = MockOCRProvider(
        canned_results=[
            OCRRegionResult(
                bbox=BoundingBox(x1=20, y1=10, x2=320, y2=45),
                text="Home Insert Animations",
            ),
            OCRRegionResult(bbox=BoundingBox(x1=20, y1=50, x2=300, y2=110), text="Fade Fly In"),
        ]
    )
    engine = IncrementalOCREngine(provider, SessionOCRCache(cfg), cfg)
    frames = _build_replay_frames()

    prev = None
    diff_times_ms: list[float] = []
    for seq, (label, source_type, img) in enumerate(frames):
        if source_type == SourceType.DESKTOP_SCREEN:
            t0 = time.perf_counter()
            detect_changed_regions(prev, img, cfg)
            diff_times_ms.append((time.perf_counter() - t0) * 1000)
            prev = img
        await engine.process_frame(
            VisualFrame(
                session_id=f"bench_{'cam' if 'cam' in label else 'scr'}",
                source_id="src_1",
                source_type=source_type,
                sequence_number=seq,
            ),
            img,
        )

    assert max(diff_times_ms) < 50.0
    total_frames = len(frames)
    actual_ocr_calls = engine.full_ocr_calls + engine.region_ocr_calls
    reduction = 1.0 - (actual_ocr_calls / float(total_frames))
    assert reduction >= 0.5
    assert engine.skipped_ocr_calls >= 4
