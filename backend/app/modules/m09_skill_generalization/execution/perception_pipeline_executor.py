"""Safe CPU OpenCV executor for dynamically composed perception pipelines."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np
from backend.app.modules.m08_skill_verification.perception import (
    assess_physical_frame_quality,
)
from backend.app.modules.m09_skill_generalization.schemas import PerceptionPipelinePlan


def _resize_bounded(frame: np.ndarray, max_side: int) -> np.ndarray:
    """
    Input:
        frame (np.ndarray): RGB camera frame.
        max_side (int): Maximum allowed width/height side length in pixels.

    Processing:
        1. Downscale proportionally only when either image dimension exceeds `max_side`.

    Output:
        np.ndarray: Bounded RGB image array.

    Edge Cases Considered:
        - Returns original frame unchanged when already within limits.
    """
    h, w = frame.shape[:2]
    longest = max(h, w)
    if longest <= max_side:
        return frame
    scale = max_side / float(longest)
    return cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))))


def execute_perception_pipeline(
    frame: np.ndarray,
    plan: PerceptionPipelinePlan,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Input:
        frame (np.ndarray): Raw RGB image frame from the existing camera stream.
        plan (PerceptionPipelinePlan): Validated, allowlisted perception pipeline plan.

    Processing:
        1. Bound image size according to `plan.execution_budget.max_image_side`.
        2. Execute each allowlisted local CPU OpenCV operation in planned order.
        3. Populate unified `observed_features` dict matching Module 08 plan keys
           (`contour_closed`, `circularity`, `corner_count`, `alignment_distance`,
           `orientation_deg`, `symmetry_score`, `color_region_count`, `shape_bbox`).

    Output:
        tuple[dict[str, Any], dict[str, Any]]:
            `(frame_quality, observed_features)` ready for `AMVEService.execute_plan()`.

    Edge Cases Considered:
        - Zero `eval`, `exec`, shell execution, or cloud API calls.
        - Returns empty/partial features honestly if contours are missing or frame is blank.
    """
    if frame is None or frame.size == 0:
        return {"sharpness": 0.0, "brightness": 0.0, "is_blurry": True, "is_too_dark": True}, {}

    rgb = _resize_bounded(frame, plan.execution_budget.max_image_side)
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY) if rgb.ndim == 3 else rgb

    quality: dict[str, Any] = assess_physical_frame_quality(rgb)
    observed: dict[str, Any] = {}
    state: dict[str, Any] = {"rgb": rgb, "gray": gray}

    for op in plan.operations:
        tid = op.tool_id
        if tid == "cv.quality_assessor":
            state[op.output_key] = quality
        elif tid == "cv.adaptive_threshold":
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            state["binary"] = binary
            state[op.output_key] = binary
        elif tid == "cv.contour_extractor":
            binary = state.get("binary")
            if binary is None:
                _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                state["binary"] = binary
            contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if contours:
                largest = max(contours, key=cv2.contourArea)
                area = float(cv2.contourArea(largest))
                perim = float(cv2.arcLength(largest, closed=True))
                if area >= 60.0 and perim > 1e-6:
                    x, y, bw, bh = cv2.boundingRect(largest)
                    state["largest_contour"] = largest
                    observed["contour_closed"] = True
                    observed["circularity"] = round(
                        min(1.0, (4.0 * math.pi * area) / (perim * perim)), 4
                    )
                    observed["shape_bbox"] = {
                        "nx1": round(x / float(w), 4),
                        "ny1": round(y / float(h), 4),
                        "nx2": round((x + bw) / float(w), 4),
                        "ny2": round((y + bh) / float(h), 4),
                    }
                else:
                    observed["contour_closed"] = False
            else:
                observed["contour_closed"] = False
            state[op.output_key] = state.get("largest_contour")
        elif tid == "cv.polygon_corner_extractor":
            largest = state.get("largest_contour")
            if largest is not None:
                perim = float(cv2.arcLength(largest, closed=True))
                approx = cv2.approxPolyDP(largest, 0.03 * perim, closed=True)
                pts = approx.reshape(-1, 2)
                state["corners"] = pts
                observed["corner_count"] = int(len(pts))
                observed["corners_normalized"] = [
                    {"nx": round(float(px) / float(w), 4), "ny": round(float(py) / float(h), 4)}
                    for px, py in pts
                ]
            state[op.output_key] = state.get("corners")
        elif tid == "cv.alignment_geometry":
            binary = state.get("binary")
            largest = state.get("largest_contour")
            if largest is not None:
                # Bounding-box angle orientation (degrees)
                rect = cv2.minAreaRect(largest)
                observed["orientation_deg"] = round(float(rect[2]), 2)
                # Horizontal top/bottom corner vertical alignment deviation
                pts = state.get("corners")
                if pts is not None and len(pts) >= 2:
                    ys_sorted = sorted(float(p[1]) / float(h) for p in pts)
                    observed["alignment_distance"] = round(abs(ys_sorted[1] - ys_sorted[0]), 4)
                else:
                    observed["alignment_distance"] = 0.0
            if binary is not None:
                x, y, bw, bh = cv2.boundingRect(binary)
                if bw >= 4 and bh >= 4:
                    crop = binary[y : y + bh, x : x + bw] > 0
                    flipped = np.fliplr(crop)
                    inter = int(np.sum(crop & flipped))
                    union = int(np.sum(crop | flipped))
                    observed["symmetry_score"] = (
                        round(inter / float(union), 4) if union > 0 else 0.0
                    )
            state[op.output_key] = observed
        elif tid == "cv.color_region_extractor":
            hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
            # Count distinct saturated hue bins present in >= 1% of image area
            sat_mask = hsv[:, :, 1] > 60
            hues = hsv[:, :, 0][sat_mask]
            if hues.size > 0:
                hist, _ = np.histogram(hues, bins=6, range=(0, 180))
                min_px = max(20, int(0.01 * h * w))
                observed["color_region_count"] = int(np.sum(hist >= min_px))
            else:
                observed["color_region_count"] = 0
            state[op.output_key] = observed["color_region_count"]

    return quality, observed
