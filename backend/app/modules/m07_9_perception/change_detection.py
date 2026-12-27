"""Lightweight changed-region detection, merging, padding, and scroll/scene detection."""

from __future__ import annotations

import hashlib
import time

import cv2
import numpy as np

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    ChangeAnalysisResult,
)


def compute_region_hash(frame: np.ndarray, bbox: BoundingBox) -> str:
    """
    Input:
        frame (np.ndarray):
            RGB or grayscale image array.
        bbox (BoundingBox):
            Target region bounds inside `frame`.

    Processing:
        1. Clamp bbox to valid frame dimensions.
        2. Downsample region crop to 32x16 grayscale for lighting-tolerant hashing.
        3. Return truncated SHA-256 hex digest.

    Output:
        str:
            16-character content hash identifying visual contents of the region.

    Edge Cases Considered:
        - Returns empty hash string if clamped crop is empty.
    """
    h, w = frame.shape[:2]
    x1, y1 = max(0, min(w, bbox.x1)), max(0, min(h, bbox.y1))
    x2, y2 = max(0, min(w, bbox.x2)), max(0, min(h, bbox.y2))
    if x2 <= x1 or y2 <= y1:
        return ""
    crop = frame[y1:y2, x1:x2]
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY) if crop.ndim == 3 else crop
    tiny = cv2.resize(gray, (32, 16), interpolation=cv2.INTER_AREA)
    return hashlib.sha256(tiny.tobytes()).hexdigest()[:16]


def merge_nearby_regions(
    boxes: list[BoundingBox],
    gap_px: int,
    padding_px: int,
    frame_width: int,
    frame_height: int,
) -> list[BoundingBox]:
    """
    Input:
        boxes (list[BoundingBox]):
            Raw connected changed bounding boxes.
        gap_px (int):
            Maximum distance between two boxes to merge them into one region.
        padding_px (int):
            Safety margin added to every side to avoid clipping characters.
        frame_width (int):
            Frame width for boundary clamping.
        frame_height (int):
            Frame height for boundary clamping.

    Processing:
        1. Iteratively merge any pair of boxes whose expanded bounds overlap within `gap_px`.
        2. Apply `padding_px` to every surviving merged box and clamp to `[0, W] x [0, H]`.

    Output:
        list[BoundingBox]:
            Non-overlapping padded regions ready for incremental OCR.

    Edge Cases Considered:
        - Empty input returns empty list.
        - Changes touching frame edges are clamped cleanly without negative coordinates.
    """
    if not boxes:
        return []

    working = [b.model_copy() for b in boxes]
    merged_any = True
    while merged_any:
        merged_any = False
        result: list[BoundingBox] = []
        while working:
            curr = working.pop(0)
            i = 0
            while i < len(working):
                other = working[i]
                overlaps = not (
                    curr.x2 + gap_px < other.x1
                    or other.x2 + gap_px < curr.x1
                    or curr.y2 + gap_px < other.y1
                    or other.y2 + gap_px < curr.y1
                )
                if overlaps:
                    curr = BoundingBox(
                        x1=min(curr.x1, other.x1),
                        y1=min(curr.y1, other.y1),
                        x2=max(curr.x2, other.x2),
                        y2=max(curr.y2, other.y2),
                    )
                    working.pop(i)
                    merged_any = True
                else:
                    i += 1
            result.append(curr)
        working = result

    padded: list[BoundingBox] = []
    for box in working:
        padded.append(
            BoundingBox(
                x1=max(0, box.x1 - padding_px),
                y1=max(0, box.y1 - padding_px),
                x2=min(frame_width, box.x2 + padding_px),
                y2=min(frame_height, box.y2 + padding_px),
            )
        )
    return padded


def detect_scroll_shift(prev_gray: np.ndarray, curr_gray: np.ndarray) -> bool:
    """
    Input:
        prev_gray (np.ndarray):
            Previous grayscale frame.
        curr_gray (np.ndarray):
            Current grayscale frame matching `prev_gray` shape.

    Processing:
        1. Downsample both frames to 160x90 float32 matrices.
        2. Use OpenCV `phaseCorrelate` to estimate global vertical/horizontal translation.
        3. Return True when vertical shift exceeds 3px with strong response correlation.

    Output:
        bool:
            True when global scrolling motion is detected.

    Edge Cases Considered:
        - Returns False gracefully if frames are uniform or shapes differ.
    """
    if prev_gray.shape != curr_gray.shape or prev_gray.size == 0:
        return False
    p = cv2.resize(prev_gray, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
    c = cv2.resize(curr_gray, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
    if float(np.std(p)) < 2.0 or float(np.std(c)) < 2.0:
        return False
    shift, response = cv2.phaseCorrelate(p, c)
    _dx, dy = shift
    return response >= 0.45 and abs(dy) >= 3.5


def detect_changed_regions(
    previous_frame: np.ndarray | None,
    current_frame: np.ndarray,
    config: PerceptionConfig,
) -> ChangeAnalysisResult:
    """
    Input:
        previous_frame (np.ndarray | None):
            Previously observed RGB frame, or None on initial observation.
        current_frame (np.ndarray):
            Latest captured RGB frame.
        config (PerceptionConfig):
            Thresholds for pixel diff, minimum area, cursor filtering, and merging.

    Processing:
        1. If `previous_frame` is absent or dimensions differ, return full-scene change.
        2. Compute grayscale absolute difference and global MAD.
        3. Threshold significant pixel changes and extract external contours.
        4. Filter out tiny noise and single cursor-sized blobs.
        5. Merge nearby boxes with safety padding and check for global scroll/scene change.

    Output:
        ChangeAnalysisResult:
            Structured report containing changed region boxes in original frame coords
            plus cursor/scroll/full-scene flags and measurement latency.

    Edge Cases Considered:
        - Identical frames return `has_meaningful_change=False`.
        - Cursor-only movement returns `is_cursor_only=True` without triggering OCR.
        - Resolution changes or window switches trigger `is_full_scene_change=True`.
    """
    t0 = time.perf_counter()
    curr_h, curr_w = current_frame.shape[:2]
    full_box = BoundingBox(x1=0, y1=0, x2=curr_w, y2=curr_h)

    if previous_frame is None or previous_frame.size == 0:
        return ChangeAnalysisResult(
            has_meaningful_change=True,
            is_full_scene_change=True,
            changed_area_ratio=1.0,
            changed_regions=[full_box],
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    if previous_frame.shape[:2] != current_frame.shape[:2]:
        return ChangeAnalysisResult(
            has_meaningful_change=True,
            is_full_scene_change=True,
            changed_area_ratio=1.0,
            changed_regions=[full_box],
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    prev_gray = (
        cv2.cvtColor(previous_frame, cv2.COLOR_RGB2GRAY)
        if previous_frame.ndim == 3
        else previous_frame
    )
    curr_gray = (
        cv2.cvtColor(current_frame, cv2.COLOR_RGB2GRAY)
        if current_frame.ndim == 3
        else current_frame
    )

    diff = cv2.absdiff(prev_gray, curr_gray)
    global_mad = float(np.mean(diff))
    if global_mad < 0.25:
        return ChangeAnalysisResult(
            has_meaningful_change=False,
            global_mad=round(global_mad, 3),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    _, mask = cv2.threshold(diff, config.diff_pixel_threshold, 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_DILATE, kernel, iterations=1)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    raw_boxes: list[BoundingBox] = []
    max_blob_area = 0
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        area = w * h
        if area < config.min_region_area_px:
            continue
        max_blob_area = max(max_blob_area, area)
        raw_boxes.append(BoundingBox(x1=x, y1=y, x2=x + w, y2=y + h))

    if not raw_boxes:
        return ChangeAnalysisResult(
            has_meaningful_change=False,
            global_mad=round(global_mad, 3),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    # Single tiny isolated blob represents pointer/cursor movement rather than UI text change
    if len(raw_boxes) == 1 and max_blob_area <= config.max_cursor_area_px:
        return ChangeAnalysisResult(
            has_meaningful_change=False,
            is_cursor_only=True,
            global_mad=round(global_mad, 3),
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )

    merged = merge_nearby_regions(
        raw_boxes,
        gap_px=config.region_merge_gap_px,
        padding_px=config.region_padding_px,
        frame_width=curr_w,
        frame_height=curr_h,
    )
    frame_area = float(max(1, curr_w * curr_h))
    changed_ratio = min(1.0, sum(b.area() for b in merged) / frame_area)
    is_scroll = changed_ratio >= config.scroll_shift_ratio_threshold and detect_scroll_shift(
        prev_gray, curr_gray
    )
    is_full = changed_ratio >= config.full_refresh_area_ratio or is_scroll

    return ChangeAnalysisResult(
        has_meaningful_change=True,
        is_full_scene_change=is_full,
        is_scroll_detected=is_scroll,
        changed_area_ratio=round(changed_ratio, 4),
        global_mad=round(global_mad, 3),
        changed_regions=[full_box] if is_full else merged,
        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
    )
