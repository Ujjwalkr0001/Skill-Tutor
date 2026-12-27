"""FastAPI routes exposing Module 7.11 on-demand Gemma 4 screen understanding."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m07_11_screen_understanding.schemas import (
    EndOfUtteranceRequest,
    ScreenState,
    UsageMetrics,
)
from backend.app.modules.m07_11_screen_understanding.service import (
    ScreenUnderstandingService,
)
from backend.app.providers.sarvam.gemma_vision_provider import SarvamGemmaVisionProvider

router = APIRouter(
    prefix="/api/v1/screen-understanding",
    tags=["Module 7.11 On-Demand Gemma 4 Screen Understanding"],
)

_SERVICE = ScreenUnderstandingService()


@router.post("/frame")
async def push_local_frame(
    session_id: str = Form(...),
    source_id: str = Form("default_source"),
    source_generation: int = Form(1),
    frame: UploadFile = File(...),
) -> dict[str, object]:
    """
    Input:
        session_id (str): Active learner session ID.
        source_id (str): Active capture source ID.
        source_generation (int): Active source generation.
        frame (UploadFile): Locally captured screen or camera bytes.

    Processing:
        1. Store ONLY the latest raw frame bytes in memory (ZERO Gemma calls!).

    Output:
        dict[str, object]: Stored confirmation with `gemma_called=False`.

    Edge Cases Considered:
        - Strictly prohibits background or periodic cloud vision inference.
    """
    raw = await frame.read()
    _SERVICE.update_local_frame(
        session_id=session_id,
        image_bytes=raw,
        source_id=source_id,
        source_generation=source_generation,
    )
    return {"session_id": session_id, "stored": True, "gemma_called": False}


@router.post("/state")
async def push_local_screen_state(state: ScreenState) -> dict[str, object]:
    """
    Input:
        state (ScreenState): Local UI Automation or cached OCR state.

    Processing:
        1. Update session state if newer than existing version/generation.

    Output:
        dict[str, object]: Update confirmation.

    Edge Cases Considered:
        - Rejects older states without overwriting newer valid observations.
    """
    _SERVICE.update_local_screen_state(state)
    return {"session_id": state.session_id, "state_version": state.state_version}


@router.post("/end-of-utterance")
async def process_end_of_utterance(
    req: EndOfUtteranceRequest,
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        req (EndOfUtteranceRequest): Finalized utterance from existing voice pipeline.
        settings (AppSettings): Injected application settings holding `SARVAM_API_KEY`.

    Processing:
        1. Lazily attach real `SarvamGemmaVisionProvider` if not yet wired.
        2. Run strict on-demand router -> budget guard -> single-image Gemma if needed.

    Output:
        dict[str, object]: Route plan, instruction, and optional validated Gemma result.

    Edge Cases Considered:
        - Never retries automatically or falls back silently to mock providers.
    """
    if _SERVICE.vision_client is None:
        _SERVICE.vision_client = SarvamGemmaVisionProvider(
            settings=settings, config=_SERVICE.config
        )
    return await _SERVICE.handle_end_of_utterance(req)


@router.get("/metrics", response_model=UsageMetrics)
async def get_usage_metrics() -> UsageMetrics:
    """
    Input:
        None.

    Processing:
        1. Return current Gemma credit-conservation telemetry counters.

    Output:
        UsageMetrics: Counters including calls dispatched, skipped, cache hits, and tokens.

    Edge Cases Considered:
        - Never exposes private screenshots or API keys.
    """
    return _SERVICE.metrics


@router.delete("/session/{session_id}")
async def clear_session(session_id: str) -> dict[str, str]:
    """
    Input:
        session_id (str): Session ID to terminate or revoke.

    Processing:
        1. Clear latest frame, visual cache, dedup sets, and local state.

    Output:
        dict[str, str]: Cleanup confirmation.

    Edge Cases Considered:
        - Daily global Gemma budget counter remains preserved across sessions.
    """
    _SERVICE.revoke_permission_or_end_session(session_id)
    return {"session_id": session_id, "status": "cleared"}
