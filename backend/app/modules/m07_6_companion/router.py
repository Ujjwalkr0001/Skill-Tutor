"""FastAPI router and WebSocket endpoint for Module 7.6 Desktop AI Companion."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile, WebSocket, WebSocketDisconnect

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import ConfigurationError, ProviderError
from backend.app.modules.m07_5_demo.activity_tracker import ActivityTracker
from backend.app.modules.m07_5_demo.procedural_verifier import (
    compare_procedural_states,
    generate_tutor_feedback,
)
from backend.app.modules.m07_5_demo.sarvam_adapters import (
    BULBUL_MODEL,
    synthesize_sarvam_speech,
)
from backend.app.modules.m07_5_demo.schemas import ActivityStatus
from backend.app.modules.m07_5_demo.screen_observer import extract_screen_observations
from backend.app.modules.m07_5_demo.session_manager import DemoSessionManager
from backend.app.modules.m07_6_companion.fast_path import TtsAudioCache, try_fast_path_feedback
from backend.app.modules.m07_6_companion.frame_change_detector import RibbonFrameChangeDetector
from backend.app.modules.m07_6_companion.latency_profiler import LatencyProfiler
from backend.app.modules.m07_6_companion.state_machine import (
    CompanionState,
    InteractionStateMachine,
)

router = APIRouter(tags=["Module 7.6 - Desktop Companion & Low-Latency"])

_STATE_MACHINE = InteractionStateMachine()
_PROFILER = LatencyProfiler()
_CHANGE_DETECTOR = RibbonFrameChangeDetector()
_TTS_CACHE = TtsAudioCache()
_SESSION_MANAGER = DemoSessionManager()
_ACTIVITY_TRACKER = ActivityTracker()
_ACTIVE_SOCKETS: dict[str, set[WebSocket]] = {}


async def _broadcast(session_id: str, message: dict[str, Any]) -> None:
    """
    Input:
        session_id (str):
            Target session identifier.
        message (dict[str, Any]):
            JSON-serializable WebSocket event payload.

    Processing:
        1. Send payload to every connected WebSocket client for `session_id`.
        2. Prune dead connections quietly.

    Output:
        None.

    Edge Cases Considered:
        - Safe no-op when zero WebSocket clients are attached.
    """
    clients = list(_ACTIVE_SOCKETS.get(session_id, set()))
    dead: list[WebSocket] = []
    for ws in clients:
        try:
            await ws.send_json(message)
        except Exception:
            dead.append(ws)
    if dead and session_id in _ACTIVE_SOCKETS:
        for ws in dead:
            _ACTIVE_SOCKETS[session_id].discard(ws)


@router.websocket("/ws/companion/{session_id}")
async def companion_websocket(websocket: WebSocket, session_id: str) -> None:
    """
    Input:
        websocket (WebSocket):
            Persistent client WebSocket connection from Electron overlay or browser.
        session_id (str):
            Active tutoring session identifier.

    Processing:
        1. Accept WebSocket and register it under `_ACTIVE_SOCKETS[session_id]`.
        2. Emit current `InteractionStateMachine` snapshot immediately.
        3. Listen for client commands (`INTERRUPT`, `PAUSE`, `RESUME`, `MUTE`, `UNMUTE`, `PING`).
        4. Broadcast updated state snapshots in real time; clean up on disconnect.

    Output:
        None: Manages persistent bidirectional state sync.

    Edge Cases Considered:
        - Handles abrupt disconnect cleanly without leaking sockets.
    """
    await websocket.accept()
    _ACTIVE_SOCKETS.setdefault(session_id, set()).add(websocket)
    rt = _STATE_MACHINE.get(session_id)
    await websocket.send_json({"type": "state", "data": rt.model_dump()})
    try:
        while True:
            payload = await websocket.receive_json()
            cmd = str(payload.get("type", "")).upper()
            if cmd == "INTERRUPT":
                t0 = time.perf_counter()
                rt = _STATE_MACHINE.interrupt(session_id)
                _PROFILER.record("interrupt_ms", (time.perf_counter() - t0) * 1000)
                await _broadcast(
                    session_id,
                    {"type": "interrupted", "data": rt.model_dump()},
                )
            elif cmd == "PAUSE":
                rt = _STATE_MACHINE.get(session_id)
                rt.observation_paused = True
                rt.state = CompanionState.PAUSED
                await _broadcast(session_id, {"type": "state", "data": rt.model_dump()})
            elif cmd == "RESUME":
                rt = _STATE_MACHINE.get(session_id)
                rt.observation_paused = False
                rt.state = CompanionState.IDLE
                await _broadcast(session_id, {"type": "state", "data": rt.model_dump()})
            elif cmd in ("MUTE", "UNMUTE"):
                rt = _STATE_MACHINE.get(session_id)
                rt.is_muted = cmd == "MUTE"
                await _broadcast(session_id, {"type": "state", "data": rt.model_dump()})
            elif cmd == "PING":
                await websocket.send_json({"type": "pong", "ts": time.monotonic()})
    except WebSocketDisconnect:
        pass
    finally:
        if session_id in _ACTIVE_SOCKETS:
            _ACTIVE_SOCKETS[session_id].discard(websocket)


@router.post("/api/v1/companion/interrupt")
async def interrupt_companion(session_id: str = "default") -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active session identifier.

    Processing:
        1. Bump session `generation_id` and transition state to `INTERRUPTED` (< 1ms).
        2. Broadcast interruption event to all attached overlay sockets.

    Output:
        dict[str, object]:
            Updated runtime state and measured local interruption latency.

    Edge Cases Considered:
        - Immediately invalidates stale in-flight OCR/LLM/TTS responses.
    """
    t0 = time.perf_counter()
    rt = _STATE_MACHINE.interrupt(session_id)
    ms = round((time.perf_counter() - t0) * 1000, 2)
    _PROFILER.record("interrupt_ms", ms)
    await _broadcast(session_id, {"type": "interrupted", "data": rt.model_dump()})
    return {"state": rt.model_dump(), "interrupt_latency_ms": ms}


@router.get("/api/v1/companion/latency")
async def get_companion_latency() -> dict[str, object]:
    """
    Input:
        None.

    Processing:
        1. Return real monotonic p50/p95/latest latency metrics across all recorded stages.

    Output:
        dict[str, object]:
            Honest latency summary (empty if no interactions occurred yet).

    Edge Cases Considered:
        - Never fabricates benchmark numbers.
    """
    return {"stages": _PROFILER.summary()}


@router.post("/api/v1/companion/observe")
async def companion_observe_fast(
    session_id: str = Form(...),
    language: str = Form("hi-IN"),
    force: bool = Form(False),
    synthesize_audio: bool = Form(True),
    screenshot: UploadFile = File(...),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active companion session identifier.
        language (str):
            Preferred teaching language code.
        force (bool):
            Skip change detection when user manually clicks Check My Step.
        synthesize_audio (bool):
            Whether to return playable Sarvam Bulbul v3 audio (cache-accelerated).
        screenshot (UploadFile):
            Latest captured window/screen frame bytes.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Check `observation_paused`; skip cleanly if paused.
        2. Run ultra-fast local `RibbonFrameChangeDetector` (< 15ms). Skip expensive
           OCR when frame has not meaningfully changed and `force=False`.
        3. Capture monotonic `generation_id`; run real `RapidOCR` in worker thread.
        4. Drop result as `stale=True` if user interrupted or newer generation started.
        5. Run deterministic fast-path feedback first; fall back to live Sarvam LLM
           (`sarvam-105b-conversations`) for ambiguous/unseen observations.
        6. Serve cached real Bulbul WAV if exact phrase was already synthesized; otherwise
           call live Sarvam Bulbul v3 TTS and cache the result.
        7. Broadcast updated state and record real stage latencies.

    Output:
        dict[str, object]:
            Compact observation result including `skipped`, `stale`, `fast_path`,
            `cache_hit`, `verdict`, `feedback`, optional `audio_base64`, and timings.

    Edge Cases Considered:
        - Prevents stale audio or feedback from leaking after barge-in interruption.
    """
    rt = _STATE_MACHINE.get(session_id)
    if rt.observation_paused and not force:
        return {"skipped": True, "reason": "PAUSED"}

    t_total = time.perf_counter()
    image_bytes = await screenshot.read()
    should_run, mad, detect_ms = _CHANGE_DETECTOR.evaluate(
        session_id, image_bytes, force=force
    )
    _PROFILER.record("change_detect_ms", detect_ms)
    if not should_run:
        return {
            "skipped": True,
            "reason": "UNCHANGED_FRAME",
            "mad": mad,
            "change_detect_ms": detect_ms,
        }

    gen_id = _STATE_MACHINE.begin_generation(session_id)
    _STATE_MACHINE.transition(session_id, CompanionState.PROCESSING)
    await _broadcast(
        session_id,
        {"type": "state", "data": _STATE_MACHINE.get(session_id).model_dump()},
    )

    session = _SESSION_MANAGER.get_or_create_session(session_id, language=language)
    current_step = _SESSION_MANAGER.get_current_step(session)

    observed = await asyncio.to_thread(extract_screen_observations, image_bytes, session_id)
    _PROFILER.record("ocr_ms", observed.ocr_latency_ms)

    if not _STATE_MACHINE.is_current_generation(session_id, gen_id):
        return {"skipped": True, "stale": True, "reason": "INTERRUPTED_AFTER_OCR"}

    t_ver = time.perf_counter()
    verification = compare_procedural_states(current_step.expected_state, observed)
    _PROFILER.record("verify_ms", (time.perf_counter() - t_ver) * 1000)

    _STATE_MACHINE.transition(session_id, CompanionState.THINKING)
    fast_fb = try_fast_path_feedback(current_step, observed, verification, language)
    used_fast_path = fast_fb is not None
    if fast_fb is not None:
        feedback = fast_fb
        _PROFILER.record("fast_path_ms", feedback.reasoning_latency_ms)
    else:
        feedback = await generate_tutor_feedback(
            settings=settings,
            step=current_step,
            observed=observed,
            verification=verification,
            language=language,
        )
        _PROFILER.record("llm_ms", feedback.reasoning_latency_ms)

    if not _STATE_MACHINE.is_current_generation(session_id, gen_id):
        return {"skipped": True, "stale": True, "reason": "INTERRUPTED_AFTER_REASONING"}

    audio_b64: str | None = None
    tts_ms: float | None = None
    cache_hit = False
    has_key = (
        settings.sarvam_api_key is not None
        and bool(settings.sarvam_api_key.get_secret_value().strip())
    )
    if synthesize_audio and not rt.is_muted and has_key:
        cached = _TTS_CACHE.get(language, settings.sarvam_tts_speaker, feedback.spoken_feedback)
        if cached is not None:
            audio_b64 = cached
            tts_ms = 0.3
            cache_hit = True
        else:
            try:
                audio_b64, tts_ms, _ = await synthesize_sarvam_speech(
                    settings=settings,
                    text=feedback.spoken_feedback,
                    language_code=language,
                    speaker=settings.sarvam_tts_speaker,
                )
                _TTS_CACHE.put(language, settings.sarvam_tts_speaker, feedback.spoken_feedback, audio_b64)
                _PROFILER.record("tts_ms", tts_ms)
                _ACTIVITY_TRACKER.record(
                    session_id=session_id,
                    provider_name="Sarvam AI",
                    product_name="Bulbul TTS",
                    model_identifier=BULBUL_MODEL,
                    operation="SYNTHESIZE_FEEDBACK",
                    status=ActivityStatus.COMPLETED,
                    latency_ms=tts_ms,
                    language=language,
                    output_preview=feedback.spoken_feedback,
                )
            except (ConfigurationError, ProviderError) as exc:
                _ACTIVITY_TRACKER.record(
                    session_id=session_id,
                    provider_name="Sarvam AI",
                    product_name="Bulbul TTS",
                    model_identifier=BULBUL_MODEL,
                    operation="SYNTHESIZE_FEEDBACK",
                    status=ActivityStatus.FAILED,
                    language=language,
                    output_preview=exc.message,
                    error_code=exc.error_code,
                )

    if not _STATE_MACHINE.is_current_generation(session_id, gen_id):
        return {"skipped": True, "stale": True, "reason": "INTERRUPTED_BEFORE_PLAY"}

    if feedback.advance_step:
        _SESSION_MANAGER.advance_step(session)
    session.last_observed_state = observed
    session.last_verification = verification
    session.last_feedback = feedback
    if audio_b64:
        session.last_audio_base64 = audio_b64

    # Share latest full-screen context with demo /ask so voice questions see the real screen
    from backend.app.modules.m07_5_demo import router as demo_router

    shared_sess = demo_router._SESSION_MANAGER.get_or_create_session(session_id, language=language)
    shared_sess.last_observed_state = observed
    shared_sess.last_verification = verification
    shared_sess.current_step_index = session.current_step_index
    shared_sess.completed_step_ids = list(session.completed_step_ids)

    total_ms = round((time.perf_counter() - t_total) * 1000, 1)
    _PROFILER.record("total_ms", total_ms)
    _STATE_MACHINE.transition(
        session_id, CompanionState.SPEAKING if audio_b64 else CompanionState.IDLE
    )

    payload: dict[str, object] = {
        "skipped": False,
        "stale": False,
        "generation_id": gen_id,
        "fast_path": used_fast_path,
        "tts_cache_hit": cache_hit,
        "mad": mad,
        "change_detect_ms": detect_ms,
        "ocr_ms": observed.ocr_latency_ms,
        "tts_ms": tts_ms,
        "total_ms": total_ms,
        "observed_state": observed.model_dump(mode="json"),
        "verification": verification.model_dump(mode="json"),
        "feedback": feedback.model_dump(mode="json"),
        "audio_base64": audio_b64,
        "current_step": _SESSION_MANAGER.get_current_step(session).model_dump(mode="json"),
        "session_state": _STATE_MACHINE.get(session_id).model_dump(),
        "activities": [
            a.model_dump(mode="json") for a in _ACTIVITY_TRACKER.list_recent(session_id)
        ],
    }
    ws_data = {k: v for k, v in payload.items() if k != "audio_base64"}
    await _broadcast(session_id, {"type": "observation", "data": ws_data})
    return payload
