"""Coordinate mapping across desktop DPI/multi-monitor displays and camera viewports."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.schemas import (
    DisplayGeometry,
    VideoDisplayGeometry,
)


def map_capture_to_overlay_box(box: BoundingBox, geom: DisplayGeometry) -> BoundingBox:
    """
    Input:
        box (BoundingBox):
            Target bounding box in captured screenshot pixel coordinates.
        geom (DisplayGeometry):
            Capture resolution, target window origin (supports negative multi-monitor
            offsets), rendered window dimensions, and OS DPI scale factor.

    Processing:
        1. Compute X/Y scale factors from capture pixels to logical display pixels.
        2. Divide by `dpi_scale` when overlay coordinates are in DIPs.
        3. Translate by `(window_x, window_y)` to position cleanly above the target window.

    Output:
        BoundingBox:
            Mapped integer bounding box in Electron overlay coordinate space (clamped >= 0
            only for width/height validity).

    Edge Cases Considered:
        - Handles zero/invalid capture dimensions or DPI scales safely by falling back to 1.0.
        - Supports negative multi-monitor window origins cleanly (shifted relative to origin).
    """
    cw = float(max(1, geom.capture_width))
    ch = float(max(1, geom.capture_height))
    win_w = geom.window_width if geom.window_width > 0 else cw
    win_h = geom.window_height if geom.window_height > 0 else ch
    dpi = geom.dpi_scale if geom.dpi_scale > 0 else 1.0

    sx = (win_w / cw) / dpi
    sy = (win_h / ch) / dpi

    x1 = int(round(geom.window_x + box.x1 * sx))
    y1 = int(round(geom.window_y + box.y1 * sy))
    x2 = int(round(geom.window_x + box.x2 * sx))
    y2 = int(round(geom.window_y + box.y2 * sy))
    return BoundingBox(
        x1=max(0, x1),
        y1=max(0, y1),
        x2=max(0, max(x1, x2)),
        y2=max(0, max(y1, y2)),
    )


def map_video_to_viewport_box(box: BoundingBox, geom: VideoDisplayGeometry) -> BoundingBox:
    """
    Input:
        box (BoundingBox):
            Target bounding box in raw camera video frame coordinates.
        geom (VideoDisplayGeometry):
            Source resolution, rendered viewport dimensions, mirroring, rotation, and fit mode.

    Processing:
        1. Apply horizontal mirroring when `geom.mirrored=True` (front-facing cameras).
        2. Compute `contain` letterbox scale and offset (or `cover` crop offset).
        3. Transform box corners into viewport pixel coordinates.

    Output:
        BoundingBox:
            Aligned bounding box in displayed camera viewport pixels.

    Edge Cases Considered:
        - Handles front-camera horizontal mirroring cleanly without inverting `x1`/`x2`.
        - Accounts for letterboxing margins when video and viewport aspect ratios differ.
    """
    vw = float(max(1, geom.video_width))
    vh = float(max(1, geom.video_height))
    dw = float(max(1.0, geom.display_width))
    dh = float(max(1.0, geom.display_height))

    bx1, bx2 = float(box.x1), float(box.x2)
    by1, by2 = float(box.y1), float(box.y2)

    if geom.mirrored:
        bx1, bx2 = vw - bx2, vw - bx1

    scale = max(dw / vw, dh / vh) if geom.object_fit == "cover" else min(dw / vw, dh / vh)

    rendered_w = vw * scale
    rendered_h = vh * scale
    offset_x = (dw - rendered_w) / 2.0
    offset_y = (dh - rendered_h) / 2.0

    vx1 = int(round(offset_x + bx1 * scale))
    vy1 = int(round(offset_y + by1 * scale))
    vx2 = int(round(offset_x + bx2 * scale))
    vy2 = int(round(offset_y + by2 * scale))
    return BoundingBox(
        x1=max(0, vx1),
        y1=max(0, vy1),
        x2=max(0, max(vx1, vx2)),
        y2=max(0, max(vy1, vy2)),
    )


def box_overlaps_exclusion_mask(box: BoundingBox, excluded_regions: list[BoundingBox]) -> bool:
    """
    Input:
        box (BoundingBox):
            Candidate detected change or grounding region.
        excluded_regions (list[BoundingBox]):
            Known overlay/annotation regions that must not trigger recursive feedback.

    Processing:
        1. Check axis-aligned overlap against every excluded overlay box.

    Output:
        bool:
            True when `box` intersects an excluded overlay region.

    Edge Cases Considered:
        - Empty exclusion list returns False cleanly.
    """
    for ex in excluded_regions:
        overlaps = not (box.x2 <= ex.x1 or ex.x2 <= box.x1 or box.y2 <= ex.y1 or ex.y2 <= box.y1)
        if overlaps:
            return True
    return False
