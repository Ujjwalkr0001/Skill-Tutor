"""Lightweight CPU OpenCV template tracker keeping annotations locked to moving targets."""

from __future__ import annotations

import time

import cv2
import numpy as np

from backend.app.modules.m07_9_perception.schemas import BoundingBox
from backend.app.modules.m07_10_visual_teaching.enums import TrackingStatus
from backend.app.modules.m07_10_visual_teaching.schemas import AnnotationTrackingState


class TemplateAnnotationTracker:
    """Tracks grounded target patches across frames using normalized cross-correlation."""

    def __init__(self, confidence_threshold: float = 0.62) -> None:
        """
        Input:
            confidence_threshold (float):
                Minimum `TM_CCOEFF_NORMED` correlation required to keep displaying target.

        Processing:
            1. Store threshold and initialize per-annotation template storage.

        Output:
            None.

        Edge Cases Considered:
            - Hides annotations cleanly (`TARGET_LOST`) when match falls below threshold.
        """
        self._threshold = confidence_threshold
        self._templates: dict[str, np.ndarray] = {}
        self._states: dict[str, AnnotationTrackingState] = {}

    def initialize_target(
        self,
        annotation_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        frame: np.ndarray,
        bbox: BoundingBox,
        target_entity_id: str = "",
    ) -> AnnotationTrackingState | None:
        """
        Input:
            annotation_id (str):
                Annotation ID bound to this tracker.
            source_id (str):
                Active capture source ID.
            source_generation (int):
                Active source generation.
            frame_id (str):
                Initial frame identifier.
            frame (np.ndarray):
                RGB or grayscale frame containing the grounded target.
            bbox (BoundingBox):
                Initial grounded bounding box.
            target_entity_id (str):
                Optional underlying entity reference.

        Processing:
            1. Crop target patch from grayscale frame.
            2. Store patch template and initialize `AnnotationTrackingState`.

        Output:
            AnnotationTrackingState | None:
                Initial tracking state or None if target patch is degenerate.

        Edge Cases Considered:
            - Returns None if cropped patch is smaller than 6x6 pixels.
        """
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
        h, w = gray.shape[:2]
        x1, y1 = max(0, min(w, bbox.x1)), max(0, min(h, bbox.y1))
        x2, y2 = max(0, min(w, bbox.x2)), max(0, min(h, bbox.y2))
        if x2 - x1 < 6 or y2 - y1 < 6:
            return None
        self._templates[annotation_id] = gray[y1:y2, x1:x2].copy()
        state = AnnotationTrackingState(
            annotation_id=annotation_id,
            target_entity_id=target_entity_id,
            source_id=source_id,
            source_generation=source_generation,
            initial_frame_id=frame_id,
            latest_frame_id=frame_id,
            initial_geometry=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
            current_geometry=BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2),
            tracking_status=TrackingStatus.TRACKING,
        )
        self._states[annotation_id] = state
        return state.model_copy(deep=True)

    def update(
        self,
        annotation_id: str,
        source_id: str,
        source_generation: int,
        frame_id: str,
        frame: np.ndarray,
    ) -> AnnotationTrackingState | None:
        """
        Input:
            annotation_id (str):
                Tracked annotation identifier.
            source_id (str):
                Current frame source ID.
            source_generation (int):
                Current frame source generation.
            frame_id (str):
                Current frame ID.
            frame (np.ndarray):
                New RGB or grayscale frame.

        Processing:
            1. Validate source ID and generation match; invalidate immediately on switch.
            2. Match stored template against `frame` via OpenCV `TM_CCOEFF_NORMED`.
            3. Update `current_geometry` when score >= threshold; otherwise mark `TARGET_LOST`
               so renderer hides the annotation rather than showing stale coordinates.

        Output:
            AnnotationTrackingState | None:
                Updated tracking state, or None if tracker was never initialized.

        Edge Cases Considered:
            - Handles templates larger than the new frame safely by marking `TARGET_LOST`.
            - Source changes transition tracker directly to `INVALIDATED`.
        """
        state = self._states.get(annotation_id)
        tmpl = self._templates.get(annotation_id)
        if state is None or tmpl is None:
            return None

        now = time.time()
        state.latest_frame_id = frame_id
        state.last_updated_at = now

        if source_id != state.source_id or source_generation != state.source_generation:
            state.tracking_status = TrackingStatus.INVALIDATED
            state.visibility_status = "HIDDEN"
            state.tracking_confidence = 0.0
            return state.model_copy(deep=True)

        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
        th, tw = tmpl.shape[:2]
        fh, fw = gray.shape[:2]
        if th >= fh or tw >= fw:
            state.tracking_status = TrackingStatus.TARGET_LOST
            state.visibility_status = "HIDDEN"
            state.tracking_confidence = 0.0
            return state.model_copy(deep=True)

        res = cv2.matchTemplate(gray, tmpl, cv2.TM_CCOEFF_NORMED)
        _min_val, max_val, _min_loc, max_loc = cv2.minMaxLoc(res)
        score = float(max(0.0, max_val))
        state.tracking_confidence = round(score, 3)

        if score >= self._threshold:
            nx, ny = max_loc
            state.current_geometry = BoundingBox(x1=nx, y1=ny, x2=nx + tw, y2=ny + th)
            was_lost = state.tracking_status in (
                TrackingStatus.TARGET_LOST,
                TrackingStatus.REACQUIRING,
            )
            state.tracking_status = (
                TrackingStatus.REACQUIRED if was_lost else TrackingStatus.TRACKING
            )
            state.visibility_status = "VISIBLE"
            state.occlusion_status = "CLEAR"
            state.last_verified_at = now
        else:
            state.reacquisition_attempts += 1
            state.tracking_status = TrackingStatus.TARGET_LOST
            state.visibility_status = "HIDDEN"
            state.occlusion_status = "OCCLUDED_OR_LOST"

        return state.model_copy(deep=True)

    def remove(self, annotation_id: str) -> None:
        """
        Input:
            annotation_id (str):
                Annotation ID whose tracker should be dropped.

        Processing:
            1. Delete stored patch template and tracking state.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke on unknown annotation IDs.
        """
        self._templates.pop(annotation_id, None)
        self._states.pop(annotation_id, None)
