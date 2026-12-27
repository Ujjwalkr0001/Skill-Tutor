"""Integration tests for dynamic target tracking, occlusion loss, and reacquisition."""

from __future__ import annotations

import numpy as np
from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.enums import TrackingStatus
from backend.app.modules.m07_10_visual_teaching.tracking import TemplateAnnotationTracker


def test_template_tracker_follows_target_loses_occlusion_and_reacquires() -> None:
    """
    Input:
        Synthetic frame containing a distinct textured target moved, hidden, then restored.

    Processing:
        1. Initialize tracker at `(40, 40, 90, 90)`.
        2. Shift target right by +80px and verify tracked bounding box moves accurately.
        3. Remove target (simulate occlusion) and verify `TARGET_LOST` + `HIDDEN`.
        4. Restore target and verify `REACQUIRED` + `VISIBLE`.
        5. Switch `source_generation` and verify `INVALIDATED`.

    Output:
        None (asserts exact tracking state transitions and coordinates).

    Edge Cases Considered:
        - Never continues showing annotation at stale coordinates when target disappears.
    """
    rng = np.random.default_rng(42)
    patch = rng.integers(0, 255, size=(50, 50, 3), dtype=np.uint8)

    f0 = np.full((240, 320, 3), 240, dtype=np.uint8)
    f0[40:90, 40:90] = patch

    tracker = TemplateAnnotationTracker(confidence_threshold=0.7)
    init = tracker.initialize_target(
        "ann1", "cam", 1, "f0", f0, BoundingBox(x1=40, y1=40, x2=90, y2=90)
    )
    assert init is not None

    f1 = np.full((240, 320, 3), 240, dtype=np.uint8)
    f1[40:90, 120:170] = patch
    st1 = tracker.update("ann1", "cam", 1, "f1", f1)
    assert st1 is not None
    assert st1.tracking_status == TrackingStatus.TRACKING
    assert abs(st1.current_geometry.x1 - 120) <= 2

    occluded = np.full((240, 320, 3), 240, dtype=np.uint8)
    st2 = tracker.update("ann1", "cam", 1, "f2", occluded)
    assert st2 is not None
    assert st2.tracking_status == TrackingStatus.TARGET_LOST
    assert st2.visibility_status == "HIDDEN"

    st3 = tracker.update("ann1", "cam", 1, "f3", f1)
    assert st3 is not None
    assert st3.tracking_status == TrackingStatus.REACQUIRED
    assert st3.visibility_status == "VISIBLE"

    st4 = tracker.update("ann1", "other", 2, "f4", f1)
    assert st4 is not None
    assert st4.tracking_status == TrackingStatus.INVALIDATED
