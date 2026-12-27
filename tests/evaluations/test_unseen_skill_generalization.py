"""Held-out unseen physical skill evaluation for Module 09 (zero skill-specific code)."""

from __future__ import annotations

import time

import cv2
import numpy as np
from backend.app.modules.m08_skill_verification.enums import SkillVerdict
from backend.app.modules.m09_skill_generalization.enums import CapabilityStatus
from backend.app.modules.m09_skill_generalization.schemas import LearningObjectiveInput
from backend.app.modules.m09_skill_generalization.service import SkillGeneralizationService


def test_unseen_geometric_craft_polygon_corners_and_error_localization() -> None:
    """
    Input:
        Unfamiliar geometric craft objective expecting a closed 4-corner square shape,
        tested against a correct square image and an incorrect triangle image.

    Processing:
        1. Prepare generalized plan with zero skill-specific branches.
        2. Execute on square frame -> assert `CORRECT` and cache hit latency.
        3. Execute on triangle frame -> assert `INCORRECT` with localized `ERROR_REGION`.

    Output:
        None (asserts real CPU OpenCV execution and localization).

    Edge Cases Considered:
        - Proves unseen multi-corner verification works purely via composed tools.
    """
    svc = SkillGeneralizationService()
    obj = LearningObjectiveInput(
        skill_id="unseen_paper_craft",
        task_id="fold_four_corners",
        objective_text="Fold the paper to form a closed boundary with 4 corners.",
        expected_values={"corner_count": 4},
    )
    bundle = svc.prepare_plan(obj)
    assert bundle.is_executable

    t_cache = time.perf_counter()
    hit = svc.prepare_plan(obj)
    cache_ms = (time.perf_counter() - t_cache) * 1000
    assert hit.bundle_id == bundle.bundle_id
    assert cache_ms < 20.0

    # Correct 4-corner square
    square_img = np.full((320, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(square_img, (70, 70), (250, 250), (0, 0, 0), -1)
    ok_out = svc.execute_bundle_on_frame(bundle, square_img, {"corner_count": 4})
    assert ok_out["result"].verdict == SkillVerdict.CORRECT
    assert ok_out["observed_features"]["corner_count"] == 4

    # Incorrect 3-corner triangle
    tri_img = np.full((320, 320, 3), 255, dtype=np.uint8)
    tri_pts = np.array([[160, 60], [60, 250], [260, 250]], dtype=np.int32)
    cv2.fillPoly(tri_img, [tri_pts], (0, 0, 0))
    bad_out = svc.execute_bundle_on_frame(bundle, tri_img, {"corner_count": 4})
    assert bad_out["result"].verdict == SkillVerdict.INCORRECT
    assert bad_out["observed_features"]["corner_count"] == 3
    assert len(bad_out["result"].corrective_annotations) >= 1


def test_unseen_symmetry_pattern_and_asymmetric_failure() -> None:
    """
    Input:
        Unfamiliar rangoli-style objective requiring bilateral symmetry of a closed shape.

    Processing:
        1. Prepare generalized plan discovering contour + bilateral symmetry dynamically.
        2. Score symmetric diamond/circle -> expect `CORRECT`.
        3. Score heavily skewed L-shape -> expect non-`CORRECT` verdict with feedback.

    Output:
        None (asserts generalized symmetry loss works without rangoli-specific code).

    Edge Cases Considered:
        - Never uses hardcoded rangoli templates or coordinates.
    """
    svc = SkillGeneralizationService()
    obj = LearningObjectiveInput(
        skill_id="unseen_decorative_pattern",
        task_id="balanced_motif",
        objective_text="Create a symmetrical balanced shape contour.",
        expected_values={"symmetry_score": 1.0},
    )
    bundle = svc.prepare_plan(obj)
    assert bundle.is_executable

    sym_img = np.full((320, 320, 3), 255, dtype=np.uint8)
    cv2.circle(sym_img, (160, 160), 90, (0, 0, 0), -1)
    ok_out = svc.execute_bundle_on_frame(bundle, sym_img, {"symmetry_score": 1.0})
    assert ok_out["result"].verdict == SkillVerdict.CORRECT
    assert ok_out["observed_features"]["symmetry_score"] >= 0.9

    asym_img = np.full((320, 320, 3), 255, dtype=np.uint8)
    pts = np.array([[60, 80], [110, 80], [110, 220], [270, 220], [270, 260], [60, 260]])
    cv2.fillPoly(asym_img, [pts], (0, 0, 0))
    bad_out = svc.execute_bundle_on_frame(bundle, asym_img, {"symmetry_score": 1.0})
    assert bad_out["result"].verdict in {SkillVerdict.INCORRECT, SkillVerdict.PARTIALLY_CORRECT}
    assert bad_out["observed_features"]["symmetry_score"] < 0.75


def test_unseen_unobservable_property_reported_honestly() -> None:
    """
    Input:
        Objective requiring `internal thickness` of an opaque box using RGB camera only.

    Processing:
        1. Prepare generalized plan.
        2. Verify plan is marked non-executable with `UNOBSERVABLE_WITH_CURRENT_SENSORS`.
        3. Execute on blank frame and confirm `UNSUPPORTED` verdict (never fabricated).

    Output:
        None (asserts honest capability gap detection).

    Edge Cases Considered:
        - Prevents hallucinating unobservable measurements.
    """
    svc = SkillGeneralizationService()
    obj = LearningObjectiveInput(
        skill_id="unseen_woodwork",
        task_id="check_wall",
        objective_text="Measure the internal thickness of this opaque wooden box.",
    )
    bundle = svc.prepare_plan(obj)
    assert not bundle.is_executable
    assert any(
        g.status == CapabilityStatus.UNOBSERVABLE_WITH_CURRENT_SENSORS
        for g in bundle.gap_report.gaps
    )
    assert any(p.deployment_status == "NOT_APPROVED" for p in bundle.expansion_proposals)

    img = np.full((200, 200, 3), 255, dtype=np.uint8)
    res = svc.execute_bundle_on_frame(bundle, img, {})
    assert res["result"].verdict == SkillVerdict.UNSUPPORTED
