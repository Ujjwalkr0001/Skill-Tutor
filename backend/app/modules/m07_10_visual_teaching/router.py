"""FastAPI routes exposing Module 7.10 closed-loop visual teaching and annotations."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from backend.app.modules.m07_9_perception.schemas import BoundingBox, OCRRegionState
from backend.app.modules.m07_10_visual_teaching.coordinates import (
    map_capture_to_overlay_box,
    map_video_to_viewport_box,
)
from backend.app.modules.m07_10_visual_teaching.enums import ActionLifecycleStatus
from backend.app.modules.m07_10_visual_teaching.schemas import (
    AnnotationSpecification,
    DisplayGeometry,
    TeachingStepSpec,
    VideoDisplayGeometry,
    VisualTeachingEvent,
)
from backend.app.modules.m07_10_visual_teaching.service import VisualTeachingService

router = APIRouter(prefix="/api/v1/visual-teaching", tags=["Module 7.10 Visual Teaching"])

_SERVICE = VisualTeachingService()


class RegisterLessonRequest(BaseModel):
    """Payload to bind ordered skill-agnostic teaching steps to a session."""

    session_id: str
    steps: list[TeachingStepSpec]


class GroundStepRequest(BaseModel):
    """Payload to ground and annotate the active step from current OCR regions."""

    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = "frame_0"
    regions: list[OCRRegionState] = []
    language: str = "hi-IN"


class EvaluateActionRequest(BaseModel):
    """Payload for automatic closed-loop verification and step progression."""

    session_id: str
    source_id: str = "default_source"
    source_generation: int = 1
    frame_id: str = "frame_1"
    observed_features: dict[str, Any] = {}
    action_lifecycle: ActionLifecycleStatus = ActionLifecycleStatus.COMPLETED
    next_frame_regions: list[OCRRegionState] = []
    wrong_box: BoundingBox | None = None
    language: str = "hi-IN"


class DesktopMapRequest(BaseModel):
    """Payload to map capture pixels to Electron overlay coordinates."""

    box: BoundingBox
    geometry: DisplayGeometry


class VideoMapRequest(BaseModel):
    """Payload to map camera video pixels to displayed viewport coordinates."""

    box: BoundingBox
    geometry: VideoDisplayGeometry


@router.post("/lesson")
async def register_lesson(req: RegisterLessonRequest) -> dict[str, object]:
    """
    Input:
        req (RegisterLessonRequest):
            Session ID and ordered teaching steps.

    Processing:
        1. Register steps in `_SERVICE` and reset prior progression state.

    Output:
        dict[str, object]:
            Session ID and first active step snapshot.

    Edge Cases Considered:
        - Returns `first_step=None` cleanly when step list is empty.
    """
    first = _SERVICE.register_lesson_steps(req.session_id, req.steps)
    return {
        "session_id": req.session_id,
        "first_step": first.model_dump(mode="json") if first else None,
    }


@router.post("/ground")
async def ground_current_step(req: GroundStepRequest) -> dict[str, object]:
    """
    Input:
        req (GroundStepRequest):
            Active session/source metadata and real OCR regions from the current frame.

    Processing:
        1. Ground active step target and plan synchronized annotation response.

    Output:
        dict[str, object]:
            JSON containing `grounding` and `response`.

    Edge Cases Considered:
        - Never fabricates coordinates when target is absent or ambiguous.
    """
    grounding, response = _SERVICE.ground_and_annotate_current_step(
        session_id=req.session_id,
        source_id=req.source_id,
        source_generation=req.source_generation,
        frame_id=req.frame_id,
        regions=req.regions,
        language=req.language,
    )
    return {
        "grounding": grounding.model_dump(mode="json") if grounding else None,
        "response": response.model_dump(mode="json"),
    }


@router.post("/evaluate")
async def evaluate_action(req: EvaluateActionRequest) -> dict[str, object]:
    """
    Input:
        req (EvaluateActionRequest):
            Actual observed features, action lifecycle state, and optional next regions.

    Processing:
        1. Verify outcome against expected state and automatically advance or correct.

    Output:
        dict[str, object]:
            JSON containing `verification` and synchronized `response`.

    Edge Cases Considered:
        - Idempotent against duplicate verification requests.
    """
    ver, response = _SERVICE.evaluate_action_and_progress(
        session_id=req.session_id,
        source_id=req.source_id,
        source_generation=req.source_generation,
        frame_id=req.frame_id,
        observed_features=req.observed_features,
        action_lifecycle=req.action_lifecycle,
        next_frame_regions=req.next_frame_regions,
        wrong_box=req.wrong_box,
        language=req.language,
    )
    return {
        "verification": ver.model_dump(mode="json") if ver else None,
        "response": response.model_dump(mode="json"),
    }


@router.post("/map/desktop", response_model=BoundingBox)
async def map_desktop_coords(req: DesktopMapRequest) -> BoundingBox:
    """
    Input:
        req (DesktopMapRequest):
            Capture box and target display/window DPI geometry.

    Processing:
        1. Transform capture pixel coordinates into Electron overlay coordinates.

    Output:
        BoundingBox:
            Mapped overlay rectangle.

    Edge Cases Considered:
        - Guards against zero DPI scale or zero capture dimensions.
    """
    return map_capture_to_overlay_box(req.box, req.geometry)


@router.post("/map/video", response_model=BoundingBox)
async def map_video_coords(req: VideoMapRequest) -> BoundingBox:
    """
    Input:
        req (VideoMapRequest):
            Video-frame box and viewport geometry (including mirror & fit mode).

    Processing:
        1. Transform video pixels to displayed viewport coordinates.

    Output:
        BoundingBox:
            Mapped viewport rectangle.

    Edge Cases Considered:
        - Correctly mirrors front-camera horizontal coordinates.
    """
    return map_video_to_viewport_box(req.box, req.geometry)


@router.get("/annotations/{session_id}", response_model=list[AnnotationSpecification])
async def get_active_annotations(session_id: str) -> list[AnnotationSpecification]:
    """
    Input:
        session_id (str):
            Active learner session ID.

    Processing:
        1. Return currently active annotations for desktop/camera renderers.

    Output:
        list[AnnotationSpecification]:
            Active annotation specifications.

    Edge Cases Considered:
        - Returns empty list cleanly when no annotations are active.
    """
    return _SERVICE.lifecycle.list_active(session_id)


@router.post("/source-changed/{session_id}")
async def clear_on_source_change(session_id: str) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Session ID whose capture source changed or permission was revoked.

    Processing:
        1. Remove all active annotations and trackers immediately.

    Output:
        dict[str, object]:
            Removed annotation IDs.

    Edge Cases Considered:
        - Does not advance lesson step on revocation/source switch.
    """
    removed = _SERVICE.handle_source_change_or_revoke(session_id)
    return {"session_id": session_id, "removed_annotations": removed}


@router.get("/events/{session_id}", response_model=list[VisualTeachingEvent])
async def get_session_events(session_id: str) -> list[VisualTeachingEvent]:
    """
    Input:
        session_id (str):
            Active learner session ID.

    Processing:
        1. Return bounded ordered event trace for diagnostics and testing.

    Output:
        list[VisualTeachingEvent]:
            Recent session events.

    Edge Cases Considered:
        - Returns empty list for unseen sessions.
    """
    return _SERVICE.recent_events(session_id)
