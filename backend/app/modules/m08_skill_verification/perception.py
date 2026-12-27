"""Lightweight CPU OpenCV physical perception extractors for drawing, writing, and stitches."""

from __future__ import annotations

import math
from typing import Any

import cv2
import numpy as np


def assess_physical_frame_quality(
    frame: np.ndarray,
    min_sharpness: float = 35.0,
) -> dict[str, Any]:
    """
    Input:
        frame (np.ndarray): RGB or grayscale camera frame.
        min_sharpness (float): Minimum Laplacian variance threshold for clear perception.

    Processing:
        1. Convert frame to grayscale and measure Laplacian variance + mean brightness.

    Output:
        dict[str, Any]: Quality metrics including `is_blurry` and `is_too_dark`.

    Edge Cases Considered:
        - Returns `is_blurry=True` cleanly for empty/degenerate frames.
    """
    if frame is None or frame.size == 0:
        return {"sharpness": 0.0, "brightness": 0.0, "is_blurry": True, "is_too_dark": True}
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(np.mean(gray))
    return {
        "sharpness": round(sharpness, 2),
        "brightness": round(brightness, 2),
        "is_blurry": sharpness < min_sharpness,
        "is_too_dark": brightness < 25.0,
    }


def extract_circle_features(frame: np.ndarray) -> dict[str, Any]:
    """
    Input:
        frame (np.ndarray):
            RGB or grayscale image containing a dark drawn shape on a lighter background.

    Processing:
        1. Threshold foreground strokes via Otsu inverted binary threshold.
        2. Find largest external contour.
        3. Compute area, perimeter, normalized bounding box, and circularity
           `C = 4 * pi * area / perimeter^2`.

    Output:
        dict[str, Any]:
            Observed features (`contour_closed`, `circularity`, `shape_bbox`, `area_px`).

    Edge Cases Considered:
        - Handles empty contours or zero perimeter cleanly without division by zero.
    """
    if frame is None or frame.size == 0:
        return {"contour_closed": False, "circularity": None}
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
    h, w = gray.shape[:2]
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return {"contour_closed": False, "circularity": None}

    largest = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(largest))
    perim = float(cv2.arcLength(largest, closed=True))
    if area < 40.0 or perim <= 1e-6:
        return {"contour_closed": False, "circularity": None}

    x, y, bw, bh = cv2.boundingRect(largest)
    circularity = min(1.0, (4.0 * math.pi * area) / (perim * perim))
    return {
        "contour_closed": True,
        "circularity": round(circularity, 4),
        "area_px": round(area, 1),
        "shape_bbox": {
            "nx1": round(x / float(w), 4),
            "ny1": round(y / float(h), 4),
            "nx2": round((x + bw) / float(w), 4),
            "ny2": round((y + bh) / float(h), 4),
        },
    }


def extract_handwriting_a_features(frame: np.ndarray) -> dict[str, Any]:
    """
    Input:
        frame (np.ndarray):
            RGB or grayscale image containing a single dark handwritten stroke/letter.

    Processing:
        1. Extract foreground ink mask using inverted Otsu thresholding.
        2. Find bounding box of ink pixels and measure horizontal row density.
        3. Detect whether a central horizontal crossbar bridge exists in the middle band
           (`35%–75%` of character height).

    Output:
        dict[str, Any]:
            Structural features (`has_crossbar`, `crossbar_relative_height`,
            `aspect_ratio`, `character_bbox`, `expected_crossbar_line`, `crossbar_bbox`).

    Edge Cases Considered:
        - Blank images return empty features cleanly rather than guessing.
        - Explicitly does NOT claim general neural character recognition.
    """
    if frame is None or frame.size == 0:
        return {}
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
    h, w = gray.shape[:2]
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ys, xs = np.where(binary > 0)
    if ys.size < 25:
        return {}

    y1, y2 = int(ys.min()), int(ys.max())
    x1, x2 = int(xs.min()), int(xs.max())
    ch = max(1, y2 - y1 + 1)
    cw = max(1, x2 - x1 + 1)
    crop = binary[y1 : y2 + 1, x1 : x2 + 1] > 0

    # Measure row ink coverage in middle vertical band [0.35, 0.78]
    band_start = int(ch * 0.35)
    band_end = max(band_start + 1, int(ch * 0.78))
    row_densities = crop[band_start:band_end, :].mean(axis=1)
    best_rel_idx = int(np.argmax(row_densities))
    max_density = float(row_densities[best_rel_idx])
    has_crossbar = max_density >= 0.50

    crossbar_y = y1 + band_start + best_rel_idx
    crossbar_rel = round((crossbar_y - y1) / float(ch), 3)

    return {
        "has_crossbar": has_crossbar,
        "crossbar_relative_height": crossbar_rel if has_crossbar else None,
        "aspect_ratio": round(cw / float(ch), 3),
        "character_bbox": {
            "nx1": round(x1 / float(w), 4),
            "ny1": round(y1 / float(h), 4),
            "nx2": round(x2 / float(w), 4),
            "ny2": round(y2 / float(h), 4),
        },
        "expected_crossbar_line": {
            "nx1": round((x1 + cw * 0.2) / float(w), 4),
            "ny1": round((y1 + ch * 0.56) / float(h), 4),
            "nx2": round((x2 - cw * 0.2) / float(w), 4),
            "ny2": round((y1 + ch * 0.60) / float(h), 4),
        },
        "crossbar_bbox": {
            "nx1": round(x1 / float(w), 4),
            "ny1": round(max(0, crossbar_y - 4) / float(h), 4),
            "nx2": round(x2 / float(w), 4),
            "ny2": round(min(h, crossbar_y + 4) / float(h), 4),
        },
    }
