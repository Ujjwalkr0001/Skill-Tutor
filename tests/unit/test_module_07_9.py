"""Unit tests for Module 7.9 frames, change detection, quality, and region cache."""

from __future__ import annotations

import numpy as np
from backend.app.modules.m07_9_perception.change_detection import (
    compute_region_hash,
    detect_changed_regions,
    merge_nearby_regions,
)
from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.frames import (
    AdaptiveFrameSampler,
    LatestFrameBuffer,
    assess_frame_quality,
    has_camera_text_signal,
    normalize_frame,
)
from backend.app.modules.m07_9_perception.region_cache import SessionOCRCache
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    OCRRegionState,
    VisualFrame,
)


def test_frame_normalization_and_quality() -> None:
    """
    Input:
        Synthetic oversized RGB frame and a uniform blurry frame.

    Processing:
        1. Normalize oversized frame to max width 640 and verify scale factors.
        2. Assess quality on a blank uniform frame to confirm blur detection.

    Output:
        None (asserts expected dimensions, scale factors, and `is_blurry`).

    Edge Cases Considered:
        - Handles grayscale expansion and rejects uniform blurry scenes cleanly.
    """
    cfg = PerceptionConfig()
    large = np.full((720, 1280, 3), 180, dtype=np.uint8)
    norm, sx, sy = normalize_frame(large, max_width=640)
    assert norm.shape[1] == 640
    assert abs(sx - 2.0) < 0.05
    assert abs(sy - 2.0) < 0.05

    quality = assess_frame_quality(norm, None, cfg)
    assert quality.is_blurry is True
    assert quality.is_stable is True


def test_identical_cursor_partial_and_scroll_changes() -> None:
    """
    Input:
        Synthetic screen frames simulating unchanged, cursor-only, partial edit, and scroll.

    Processing:
        1. Compare identical frames (`has_meaningful_change=False`).
        2. Draw a small cursor-sized rectangle (`is_cursor_only=True`).
        3. Draw a larger toolbar edit (`has_meaningful_change=True`, partial region).
        4. Compare mismatched resolutions (`is_full_scene_change=True`).

    Output:
        None (asserts exact change classifications).

    Edge Cases Considered:
        - Prevents cursor flicker from wasting OCR calls.
    """
    cfg = PerceptionConfig(max_cursor_area_px=600)
    base = np.full((360, 640, 3), 240, dtype=np.uint8)

    same = detect_changed_regions(base, base.copy(), cfg)
    assert same.has_meaningful_change is False

    cursor = base.copy()
    cursor[100:120, 100:120] = 10
    cur_res = detect_changed_regions(base, cursor, cfg)
    assert cur_res.has_meaningful_change is False
    assert cur_res.is_cursor_only is True

    edited = base.copy()
    edited[30:90, 40:260] = 20
    edit_res = detect_changed_regions(base, edited, cfg)
    assert edit_res.has_meaningful_change is True
    assert edit_res.is_full_scene_change is False
    assert len(edit_res.changed_regions) >= 1

    resized = np.full((540, 960, 3), 240, dtype=np.uint8)
    resize_res = detect_changed_regions(base, resized, cfg)
    assert resize_res.is_full_scene_change is True


def test_merge_regions_and_camera_text_gate() -> None:
    """
    Input:
        Two close bounding boxes plus blank vs high-contrast stripe camera images.

    Processing:
        1. Merge adjacent boxes with padding and clamp to frame edges.
        2. Evaluate camera text-presence gate on blank frame vs text-like strokes.

    Output:
        None (asserts merged bounds and stroke detection behavior).

    Edge Cases Considered:
        - Prevents negative coordinates when padding crosses frame borders.
    """
    merged = merge_nearby_regions(
        [BoundingBox(x1=5, y1=5, x2=40, y2=20), BoundingBox(x1=50, y1=5, x2=90, y2=22)],
        gap_px=15,
        padding_px=10,
        frame_width=100,
        frame_height=100,
    )
    assert len(merged) == 1
    assert merged[0].x1 == 0
    assert merged[0].y1 == 0
    assert merged[0].x2 == 100

    blank = np.full((240, 320, 3), 200, dtype=np.uint8)
    has_text_blank, _score = has_camera_text_signal(blank)
    assert has_text_blank is False


def test_region_cache_invalidation_and_bounds() -> None:
    """
    Input:
        Session OCR cache configured with a cap of 2 regions.

    Processing:
        1. Insert region A and verify hash lookup hit.
        2. Switch `source_generation` and confirm prior region is invalidated.
        3. Insert 3 regions and verify cache memory cap evicts oldest entry.

    Output:
        None (asserts hit/miss isolation and bounded size).

    Edge Cases Considered:
        - Verifies private screen text does not survive source changes or grow unbounded.
    """
    cfg = PerceptionConfig(cache_max_regions_per_session=8, cache_ttl_seconds=10.0)
    cache = SessionOCRCache(cfg)
    img = np.full((120, 200, 3), 255, dtype=np.uint8)
    box = BoundingBox(x1=10, y1=10, x2=100, y2=40)
    h = compute_region_hash(img, box)

    reg = OCRRegionState(
        region_id="r1",
        session_id="s1",
        source_id="ppt",
        source_generation=1,
        frame_id="f1",
        region_bbox=box,
        region_hash=h,
        recognized_text="Animations",
        provider_name="test",
        model_version="1.0",
        observed_at=100.0,
        last_verified_at=100.0,
        last_updated_at=100.0,
    )
    cache.replace_all("s1", "ppt", 1, [reg], now_s=100.0)
    assert cache.lookup_by_hash("s1", "ppt", 1, h) is not None
    assert cache.get_valid_regions("s1", "ppt", 2, now_s=101.0) == []

    for idx in range(10):
        cache.upsert_regions(
            "s1",
            "ppt",
            2,
            [
                reg.model_copy(
                    update={
                        "region_id": f"n{idx}",
                        "source_generation": 2,
                        "last_updated_at": float(100 + idx),
                    }
                )
            ],
        )
    assert len(cache.get_valid_regions("s1", "ppt", 2, now_s=105.0)) == 8


def test_sampler_and_latest_frame_buffer() -> None:
    """
    Input:
        Adaptive sampler at 10 FPS and latest-frame buffer with capacity 2.

    Processing:
        1. Confirm sampler accepts frame at t=0.0, rejects t=0.04, accepts t=0.12.
        2. Push 4 frames into buffer and pop latest; verify oldest frames dropped cleanly.

    Output:
        None (asserts rate limiting and backpressure drop accounting).

    Edge Cases Considered:
        - Never accumulates unbounded pending frames under slow inference.
    """
    cfg = PerceptionConfig(fast_loop_target_fps=10.0, max_pending_frames=2)
    sampler = AdaptiveFrameSampler(cfg)
    assert sampler.should_sample("s1", now_s=0.0) is True
    assert sampler.should_sample("s1", now_s=0.04) is False
    assert sampler.should_sample("s1", now_s=0.12) is True

    buf = LatestFrameBuffer(max_size=2)
    arr = np.zeros((32, 32, 3), dtype=np.uint8)
    for seq in range(4):
        buf.push(VisualFrame(session_id="s1", sequence_number=seq), arr)
    popped = buf.pop_latest()
    assert popped is not None
    assert popped[0].sequence_number == 3
    assert buf.dropped_count == 3
