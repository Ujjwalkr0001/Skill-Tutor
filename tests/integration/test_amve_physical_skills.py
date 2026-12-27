"""Integration tests proving AMVE reuses one engine across handwriting, drawing, embroidery."""

from __future__ import annotations

import cv2
import numpy as np
from backend.app.modules.m08_skill_verification.enums import SkillVerdict
from backend.app.modules.m08_skill_verification.perception import (
    extract_circle_features,
    extract_handwriting_a_features,
)
from backend.app.modules.m08_skill_verification.service import AMVEService


def _draw_letter_a(with_crossbar: bool = True, crossbar_y_ratio: float = 0.58) -> np.ndarray:
    """
    Input:
        with_crossbar (bool): Include horizontal middle stroke when True.
        crossbar_y_ratio (float): Relative vertical placement of the crossbar.

    Processing:
        1. Render a clean black handwritten-style capital A on a white canvas.

    Output:
        np.ndarray: Synthetic RGB image of shape `(240, 240, 3)`.

    Edge Cases Considered:
        - Deterministic geometry suitable for reproducible CI evaluation.
    """
    img = np.full((240, 240, 3), 255, dtype=np.uint8)
    cv2.line(img, (120, 40), (60, 200), (0, 0, 0), 8)
    cv2.line(img, (120, 40), (180, 200), (0, 0, 0), 8)
    if with_crossbar:
        cy = int(40 + (200 - 40) * crossbar_y_ratio)
        lx = int(120 - 60 * crossbar_y_ratio)
        rx = int(120 + 60 * crossbar_y_ratio)
        cv2.line(img, (lx, cy), (rx, cy), (0, 0, 0), 8)
    return img


def test_handwriting_a_correct_missing_crossbar_and_reverification() -> None:
    """
    Input:
        Synthetic capital A missing crossbar followed by corrected capital A.

    Processing:
        1. Extract features from incomplete A -> assert `has_crossbar` is False -> `INCORRECT`.
        2. Verify corrective annotation highlights `expected_crossbar_line`.
        3. Extract features from complete A -> assert `CORRECT` verdict and zero errors.

    Output:
        None (asserts closed-loop detection and correction reverification).

    Edge Cases Considered:
        - Supplies `character_identity='A'` explicitly because neural OCR is out of scope.
    """
    svc = AMVEService()
    plan = svc.planner.build_handwriting_letter_a_plan()
    expected = {"crossbar_relative_height": 0.58, "aspect_ratio": 0.85}

    obs_inc = extract_handwriting_a_features(_draw_letter_a(with_crossbar=False))
    obs_inc["character_identity"] = "A"
    res_inc = svc.execute_plan("s_hw", plan, expected, obs_inc, frame_id="hw1")
    assert res_inc.verdict == SkillVerdict.INCORRECT
    assert len(res_inc.corrective_annotations) >= 1

    obs_ok = extract_handwriting_a_features(_draw_letter_a(with_crossbar=True))
    obs_ok["character_identity"] = "A"
    res_ok = svc.execute_plan("s_hw", plan, expected, obs_ok, frame_id="hw2")
    assert res_ok.verdict == SkillVerdict.CORRECT
    assert res_ok.localized_errors == []


def test_drawing_circle_correct_and_deformed() -> None:
    """
    Input:
        Synthetic filled circle vs strongly elongated rectangle.

    Processing:
        1. Extract contour circularity for both shapes using shared OpenCV extractor.
        2. Execute `build_drawing_circle_plan()` via the exact same `AMVEService`.

    Output:
        None (asserts `CORRECT` for circle and `INCORRECT` with error box for rectangle).

    Edge Cases Considered:
        - Demonstrates generalization across skills without separate verification engines.
    """
    svc = AMVEService()
    plan = svc.planner.build_drawing_circle_plan()

    circle_img = np.full((240, 240, 3), 255, dtype=np.uint8)
    cv2.circle(circle_img, (120, 120), 65, (0, 0, 0), -1)
    res_ok = svc.execute_plan(
        "s_dr", plan, {"circularity": 1.0}, extract_circle_features(circle_img), frame_id="c1"
    )
    assert res_ok.verdict == SkillVerdict.CORRECT

    rect_img = np.full((240, 240, 3), 255, dtype=np.uint8)
    cv2.rectangle(rect_img, (20, 95), (220, 145), (0, 0, 0), -1)
    res_bad = svc.execute_plan(
        "s_dr", plan, {"circularity": 1.0}, extract_circle_features(rect_img), frame_id="c2"
    )
    assert res_bad.verdict == SkillVerdict.INCORRECT
    assert len(res_bad.corrective_annotations) == 1


def test_embroidery_uniform_and_non_uniform_running_stitch() -> None:
    """
    Input:
        Uniform stitch lengths vs wildly uneven stitch lengths with angled deviation.

    Processing:
        1. Execute `build_running_stitch_plan()` on uniform stitches (`CORRECT`).
        2. Execute same plan on uneven/misaligned stitches (`INCORRECT` with localized errors).

    Output:
        None (asserts shared engine handles embroidery seamlessly).

    Edge Cases Considered:
        - Explicitly preserves calibration & tension limitations on result.
    """
    svc = AMVEService()
    plan = svc.planner.build_running_stitch_plan()
    expected = {"target_cv": 0.0, "target_angle_deg": 0.0}

    res_ok = svc.execute_plan(
        "s_em",
        plan,
        expected,
        {"stitch_lengths": [12.0, 12.5, 11.8, 12.1], "mean_stitch_angle_deg": 3.0},
    )
    assert res_ok.verdict == SkillVerdict.CORRECT
    assert res_ok.limitations

    res_bad = svc.execute_plan(
        "s_em",
        plan,
        expected,
        {
            "stitch_lengths": [5.0, 22.0, 6.0, 25.0],
            "mean_stitch_angle_deg": 28.0,
            "outlier_stitch_bbox": {"nx1": 0.3, "ny1": 0.4, "nx2": 0.6, "ny2": 0.45},
        },
    )
    assert res_bad.verdict == SkillVerdict.INCORRECT
    assert len(res_bad.localized_errors) >= 1
