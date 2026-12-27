"""Unit tests for Module 7.10 coordinates, visual grounding, and annotation lifecycle."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionState
from backend.app.modules.m07_10_visual_teaching.annotation import (
    AnnotationLifecycleManager,
    AnnotationPlanner,
)
from backend.app.modules.m07_10_visual_teaching.coordinates import (
    box_overlaps_exclusion_mask,
    map_capture_to_overlay_box,
    map_video_to_viewport_box,
)
from backend.app.modules.m07_10_visual_teaching.enums import (
    AnnotationLifecycleState,
    GroundingOutcome,
)
from backend.app.modules.m07_10_visual_teaching.grounding import VisualGroundingEngine
from backend.app.modules.m07_10_visual_teaching.schemas import (
    DisplayGeometry,
    TeachingStepSpec,
    VideoDisplayGeometry,
)


def _region(text: str, box: BoundingBox, gen: int = 1, src: str = "ppt") -> OCRRegionState:
    """
    Input:
        text (str): Recognized label text.
        box (BoundingBox): Real bounding box coordinates.
        gen (int): Source generation number.
        src (str): Capture source ID.

    Processing:
        1. Construct an `OCRRegionState` test fixture cleanly.

    Output:
        OCRRegionState: Populated region state instance.

    Edge Cases Considered:
        - Supplies deterministic timestamps and high confidence for repeatability.
    """
    return OCRRegionState(
        region_id=f"r_{text}_{box.y1}",
        session_id="s1",
        source_id=src,
        source_generation=gen,
        frame_id="f1",
        region_bbox=box,
        region_hash="abc123",
        recognized_text=text,
        recognition_confidence=0.95,
        detection_confidence=0.95,
        provider_name="RapidOCR",
        model_version="1.4",
        observed_at=100.0,
        last_verified_at=100.0,
        last_updated_at=100.0,
    )


def test_desktop_and_video_coordinate_mapping_and_exclusion() -> None:
    """
    Input:
        Sample capture bounding box, DPI-scaled desktop geometry, mirrored camera geometry,
        and overlay exclusion mask.

    Processing:
        1. Map capture coordinates with 2x DPI scaling and window offset.
        2. Map camera coordinates with horizontal mirroring and `contain` letterboxing.
        3. Verify overlap check detects recursive overlay region intersection.

    Output:
        None (asserts exact transformed coordinates and overlap result).

    Edge Cases Considered:
        - Ensures front-camera mirroring preserves `x1 <= x2`.
    """
    d_box = map_capture_to_overlay_box(
        BoundingBox(x1=100, y1=50, x2=200, y2=90),
        DisplayGeometry(
            capture_width=1000,
            capture_height=500,
            window_x=20,
            window_y=10,
            window_width=1000,
            window_height=500,
            dpi_scale=2.0,
        ),
    )
    assert (d_box.x1, d_box.y1, d_box.x2, d_box.y2) == (70, 35, 120, 55)

    v_box = map_video_to_viewport_box(
        BoundingBox(x1=10, y1=20, x2=110, y2=70),
        VideoDisplayGeometry(
            video_width=640,
            video_height=480,
            display_width=640,
            display_height=480,
            mirrored=True,
        ),
    )
    assert v_box.x1 == 530
    assert v_box.x2 == 630

    assert box_overlaps_exclusion_mask(d_box, [BoundingBox(x1=60, y1=30, x2=90, y2=50)]) is True
    assert (
        box_overlaps_exclusion_mask(d_box, [BoundingBox(x1=500, y1=500, x2=550, y2=550)]) is False
    )


def test_grounding_handles_grounded_ambiguous_missing_and_stale() -> None:
    """
    Input:
        Real-like OCR regions representing toolbar + duplicate slide labels + stale generation.

    Processing:
        1. Ground unique `Animations` tab (`GROUNDED`).
        2. Ground duplicate `Fade` without tie-break (`AMBIGUOUS`), then with top tie-break.
        3. Ground missing `Zoom` (`TARGET_NOT_VISIBLE`, no coords fabricated).
        4. Ground against mismatched generation (`INSUFFICIENT_EVIDENCE`).

    Output:
        None (asserts exact grounding outcomes).

    Edge Cases Considered:
        - Never invents coordinates when target is absent or stale.
    """
    engine = VisualGroundingEngine()
    regions = [
        _region("Animations", BoundingBox(x1=220, y1=25, x2=310, y2=50)),
        _region("Fade", BoundingBox(x1=100, y1=70, x2=150, y2=100)),
        _region("Fade", BoundingBox(x1=100, y1=260, x2=150, y2=290)),
    ]

    ok = engine.ground_from_ocr_regions(
        "s1", "ppt", 1, "f1", "step1", "Animations tab", ["animations"], regions
    )
    assert ok.visibility_status == GroundingOutcome.GROUNDED
    assert ok.bounding_box is not None and ok.bounding_box.x1 == 220

    amb = engine.ground_from_ocr_regions(
        "s1", "ppt", 1, "f1", "step2", "Fade button", ["fade"], regions, prefer_top_region=False
    )
    assert amb.visibility_status == GroundingOutcome.AMBIGUOUS

    tie = engine.ground_from_ocr_regions(
        "s1", "ppt", 1, "f1", "step2", "Fade button", ["fade"], regions, prefer_top_region=True
    )
    assert tie.visibility_status == GroundingOutcome.GROUNDED
    assert tie.bounding_box is not None and tie.bounding_box.y1 == 70

    missing = engine.ground_from_ocr_regions(
        "s1", "ppt", 1, "f1", "step3", "Zoom button", ["zoom"], regions
    )
    assert missing.visibility_status == GroundingOutcome.TARGET_NOT_VISIBLE
    assert missing.bounding_box is None

    stale = engine.ground_from_ocr_regions(
        "s1", "ppt", 2, "f2", "step1", "Animations tab", ["animations"], regions
    )
    assert stale.visibility_status == GroundingOutcome.INSUFFICIENT_EVIDENCE


def test_annotation_lifecycle_expiry_and_source_cleanup() -> None:
    """
    Input:
        Grounded annotation registered with an expiration time.

    Processing:
        1. Plan annotation from grounded result.
        2. Register and verify expiry removes stale annotation.
        3. Register another annotation and confirm source-change cleanup clears it.

    Output:
        None (asserts active list updates cleanly).

    Edge Cases Considered:
        - Accessible `visual_style` always includes non-color `badgeLabel`.
    """
    engine = VisualGroundingEngine()
    g = engine.ground_from_ocr_regions(
        "s1",
        "ppt",
        1,
        "f1",
        "step1",
        "Animations tab",
        ["animations"],
        [_region("Animations", BoundingBox(x1=220, y1=25, x2=310, y2=50))],
    )
    step = TeachingStepSpec(
        step_id="step1",
        instruction_text="Click Animations tab.",
        target_description="Animations tab",
        target_keywords=["animations"],
        expected_state={"active_tab": "Animations"},
    )
    planner = AnnotationPlanner()
    ann = planner.plan_instruction_annotation(step, g)
    assert ann is not None
    assert "badgeLabel" in ann.visual_style

    mgr = AnnotationLifecycleManager()
    ann.expires_at = 50.0
    mgr.register(ann)
    assert mgr.expire_stale("s1", now_s=60.0) == [ann.annotation_id]
    assert mgr.list_active("s1") == []

    ann2 = ann.model_copy(update={"annotation_id": "ann_2", "expires_at": None})
    mgr.register(ann2)
    assert mgr.transition("s1", "ann_2", AnnotationLifecycleState.DISPLAYED) is not None
    assert mgr.remove_all_for_source_change("s1") == ["ann_2"]
    assert mgr.list_active("s1") == []
