"""FastAPI routes exposing Module 7.9 adaptive perception and incremental OCR."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app.modules.m07_9_perception.enums import SourceType
from backend.app.modules.m07_9_perception.schemas import (
    AggregatedObservedState,
    PerceptionPlan,
    QuestionRoutingDecision,
    VisualFrame,
)
from backend.app.modules.m07_9_perception.service import AdaptivePerceptionService

router = APIRouter(prefix="/api/v1/perception", tags=["Module 7.9 Adaptive Perception"])

_SERVICE = AdaptivePerceptionService()


@router.get("/health")
async def perception_health() -> dict[str, object]:
    """
    Input:
        None.

    Processing:
        1. Return current OCR provider readiness, cache statistics, and invocation counters.

    Output:
        dict[str, object]:
            Module 7.9 perception health and telemetry snapshot.

    Edge Cases Considered:
        - Exposes zero private learner text in telemetry responses.
    """
    return await _SERVICE.health()


@router.post("/plan", response_model=PerceptionPlan)
async def create_perception_plan(
    session_id: str = Form(...),
    frame_id: str = Form("preview"),
    source_type: SourceType = Form(SourceType.DESKTOP_SCREEN),
    learning_objective: str = Form(""),
    has_meaningful_change: bool = Form(True),
    learner_question_urgent: bool = Form(False),
) -> PerceptionPlan:
    """
    Input:
        session_id (str):
            Active learner session ID.
        frame_id (str):
            Target frame identifier.
        source_type (SourceType):
            Input device / source classification.
        learning_objective (str):
            Current lesson objective cue.
        has_meaningful_change (bool):
            Whether fast frame diff detected meaningful change.
        learner_question_urgent (bool):
            Whether an active learner question requires prioritized execution.

    Processing:
        1. Invoke deterministic `PerceptionRouter.build_plan`.

    Output:
        PerceptionPlan:
            Minimal capability plan explaining whether OCR is required.

    Edge Cases Considered:
        - Does not invoke any LLM or OCR model during planning.
    """
    return _SERVICE.perception_router.build_plan(
        session_id=session_id,
        frame_id=frame_id,
        source_type=source_type,
        learning_objective=learning_objective,
        has_meaningful_change=has_meaningful_change,
        learner_question_urgent=learner_question_urgent,
    )


@router.post("/route-question", response_model=QuestionRoutingDecision)
async def route_voice_question(
    session_id: str = Form(...),
    question_text: str = Form(...),
) -> QuestionRoutingDecision:
    """
    Input:
        session_id (str):
            Active learner session ID.
        question_text (str):
            Spoken learner question text.

    Processing:
        1. Classify whether the question is independent of OCR or requires fresh evidence.

    Output:
        QuestionRoutingDecision:
            Typed routing decision for non-blocking voice orchestration.

    Edge Cases Considered:
        - Handles unseen sessions cleanly by marking cached state unavailable.
    """
    return _SERVICE.route_voice_question(session_id=session_id, question_text=question_text)


@router.post("/observe-frame")
async def observe_frame(
    session_id: str = Form(...),
    source_id: str = Form("default_source"),
    source_type: SourceType = Form(SourceType.DESKTOP_SCREEN),
    source_generation: int = Form(1),
    sequence_number: int = Form(0),
    learning_objective: str = Form(""),
    force_full_refresh: bool = Form(False),
    frame: UploadFile = File(...),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active learner session ID.
        source_id (str):
            Stable identifier for the selected screen or camera source.
        source_type (SourceType):
            Source device classification.
        source_generation (int):
            Monotonic counter incremented when switching windows/sources.
        sequence_number (int):
            Ordered frame sequence number used for stale-result rejection.
        learning_objective (str):
            Current lesson objective cue for capability routing.
        force_full_refresh (bool):
            Optional override to force full-frame OCR.
        frame (UploadFile):
            Encoded PNG/JPEG/WebP frame image.

    Processing:
        1. Validate and read frame bytes into memory (never saved to disk).
        2. Run deterministic perception routing, incremental/camera-gated OCR,
           and freshness-aware state aggregation.

    Output:
        dict[str, object]:
            JSON payload containing `plan`, `observation`, and `aggregated_state`.

    Edge Cases Considered:
        - Returns HTTP 400 cleanly for empty or corrupt image uploads.
    """
    raw_bytes = await frame.read()
    meta = VisualFrame(
        session_id=session_id,
        source_id=source_id,
        source_type=source_type,
        source_generation=source_generation,
        sequence_number=sequence_number,
    )
    try:
        plan, obs, agg = await _SERVICE.process_image_bytes(
            meta=meta,
            image_bytes=raw_bytes,
            learning_objective=learning_objective,
            force_full_refresh=force_full_refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "plan": plan.model_dump(mode="json"),
        "observation": obs.model_dump(mode="json"),
        "aggregated_state": agg.model_dump(mode="json"),
    }


@router.get("/state/{session_id}", response_model=AggregatedObservedState)
async def get_observed_state(session_id: str) -> AggregatedObservedState:
    """
    Input:
        session_id (str):
            Learner session ID.

    Processing:
        1. Return current aggregated freshness-aware state for the session.

    Output:
        AggregatedObservedState:
            Latest merged observation state.

    Edge Cases Considered:
        - Raises HTTP 404 when no observations exist for `session_id`.
    """
    state = _SERVICE.aggregator.get_state(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="No perception state for this session.")
    return state


@router.delete("/session/{session_id}")
async def clear_perception_session(session_id: str) -> dict[str, str]:
    """
    Input:
        session_id (str):
            Learner session ID to purge.

    Processing:
        1. Clear all cached frames, OCR region states, and aggregated state.

    Output:
        dict[str, str]:
            Confirmation payload.

    Edge Cases Considered:
        - Safe and idempotent for already-cleared sessions.
    """
    _SERVICE.clear_session(session_id)
    return {"session_id": session_id, "status": "cleared"}
