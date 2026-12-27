"""FastAPI REST & persistent WebSocket endpoints for Module 7.8 live conversation."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.modules.m07_8_live_conversation.enums import (
    LearnerAudioState,
    SpeechPriority,
    SpeechSourceType,
    TutorAudioState,
    VisualObservationState,
)
from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
    describe_streaming_capabilities,
)
from backend.app.modules.m07_8_live_conversation.schemas import (
    LiveSession,
    SpeechRequestItem,
)
from backend.app.modules.m07_8_live_conversation.session_manager import LiveSessionManager
from backend.app.modules.m07_8_live_conversation.speech_arbiter import SpeechArbiter
from backend.app.modules.m07_8_live_conversation.turn_detection import classify_turn

router = APIRouter(tags=["Module 7.8 - Live Multimodal Conversation Engine"])

_SESSIONS = LiveSessionManager()
_ARBITER = SpeechArbiter()
_SOCKETS: dict[str, set[WebSocket]] = {}


async def _broadcast(session_id: str, message: dict[str, Any]) -> None:
    """
    Input:
        session_id (str):
            Active live session identifier.
        message (dict[str, Any]):
            JSON event payload.

    Processing:
        1. Fan out payload to connected sockets and prune dead clients.

    Output:
        None.

    Edge Cases Considered:
        - Safe no-op when no sockets are attached.
    """
    dead: list[WebSocket] = []
    for ws in list(_SOCKETS.get(session_id, set())):
        try:
            await ws.send_json(message)
        except Exception:
            dead.append(ws)
    for ws in dead:
        _SOCKETS.get(session_id, set()).discard(ws)


@router.get("/api/v1/live/status")
async def get_live_engine_status(
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Return verified Sarvam streaming capabilities and stale-drop count.

    Output:
        dict[str, object]:
            Honest runtime transport capabilities without secrets.

    Edge Cases Considered:
        - Clearly notes REST low-latency fallback vs native WS streaming.
    """
    return {
        "capabilities": describe_streaming_capabilities(settings),
        "stale_dropped_count": _ARBITER.stale_dropped_count,
    }


@router.post("/api/v1/live/sessions/start", response_model=LiveSession)
async def start_live_session_endpoint(
    lesson_id: str = "demo_ppt_object_animations",
    preferred_language: str = "hi-IN",
    media_source_type: str = "DESKTOP_SCREEN",
) -> LiveSession:
    """
    Input:
        lesson_id (str):
            Selected lesson identifier.
        preferred_language (str):
            Preferred teaching language code.
        media_source_type (str):
            Selected capture source category (`DESKTOP_SCREEN` or `CAMERA`).

    Processing:
        1. Initialize a persistent multi-dimensional `LiveSession`.

    Output:
        LiveSession:
            Newly created persistent live session.

    Edge Cases Considered:
        - Independent audio, visual, and learning state dimensions initialized cleanly.
    """
    return _SESSIONS.start_session(
        lesson_id=lesson_id,
        preferred_language=preferred_language,
        media_source_type=media_source_type,
    )


@router.post("/api/v1/live/sessions/{session_id}/interrupt")
async def interrupt_live_session_endpoint(session_id: str) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active live session identifier.

    Processing:
        1. Run `SpeechArbiter.interrupt_active_response()` bumping generation ID.
        2. Broadcast interruption event over persistent WebSocket.

    Output:
        dict[str, object]:
            Interruption status, cancelled ID, flushed count, and latency.

    Edge Cases Considered:
        - Returns clean `not_found` payload if session does not exist.
    """
    sess = _SESSIONS.get_session(session_id)
    if sess is None:
        return {"interrupted": False, "reason": "session_not_found"}
    res = _ARBITER.interrupt_active_response(sess)
    await _broadcast(session_id, {"type": "interrupted", "data": res.model_dump()})
    return res.model_dump()


@router.post("/api/v1/live/sessions/{session_id}/end")
async def end_live_session_endpoint(session_id: str) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Session ID to terminate cleanly.

    Processing:
        1. End session and broadcast termination event to attached sockets.

    Output:
        dict[str, object]:
            Termination confirmation.

    Edge Cases Considered:
        - Idempotent on repeated calls.
    """
    sess = _SESSIONS.end_session(session_id)
    await _broadcast(session_id, {"type": "ended", "session_id": session_id})
    return {"session_id": session_id, "ended": sess is not None}


@router.websocket("/ws/live/{session_id}")
async def live_conversation_websocket(websocket: WebSocket, session_id: str) -> None:
    """
    Input:
        websocket (WebSocket):
            Persistent bidirectional control channel for live voice & visual tutoring.
        session_id (str):
            Live session identifier.

    Processing:
        1. Accept connection and lazily create/reuse persistent `LiveSession`.
        2. Process events (`TRANSCRIPT_PARTIAL`, `TRANSCRIPT_FINAL`, `VISUAL_INTERVENTION`,
           `INTERRUPT`, `MUTE`, `UNMUTE`, `PAUSE_VISUAL`, `RESUME_VISUAL`, `PING`).
        3. Run semantic turn detection (`classify_turn`) and unified `SpeechArbiter`.
        4. Clean up socket membership on disconnect.

    Output:
        None: Manages persistent real-time session event loop.

    Edge Cases Considered:
        - Short backchannels never interrupt active tutor speech.
        - Visual interventions preserve explicit `VISUAL_CORRECTION` source metadata.
    """
    await websocket.accept()
    sess = _SESSIONS.get_session(session_id) or _SESSIONS.start_session(session_id=session_id)
    _SOCKETS.setdefault(session_id, set()).add(websocket)
    await websocket.send_json({"type": "session", "data": sess.model_dump(mode="json")})

    try:
        while True:
            msg = await websocket.receive_json()
            ev_type = str(msg.get("type", "")).upper()
            now_ms = time.monotonic() * 1000.0

            if ev_type == "INTERRUPT":
                res = _ARBITER.interrupt_active_response(sess)
                await _broadcast(session_id, {"type": "interrupted", "data": res.model_dump()})
            elif ev_type == "MUTE":
                sess.learner_audio_state = LearnerAudioState.MUTED
                await _broadcast(
                    session_id, {"type": "session", "data": sess.model_dump(mode="json")}
                )
            elif ev_type == "UNMUTE":
                sess.learner_audio_state = LearnerAudioState.SILENT
                await _broadcast(
                    session_id, {"type": "session", "data": sess.model_dump(mode="json")}
                )
            elif ev_type == "PAUSE_VISUAL":
                sess.visual_observation_state = VisualObservationState.PAUSED
                await _broadcast(
                    session_id, {"type": "session", "data": sess.model_dump(mode="json")}
                )
            elif ev_type == "RESUME_VISUAL":
                sess.visual_observation_state = VisualObservationState.OBSERVING
                await _broadcast(
                    session_id, {"type": "session", "data": sess.model_dump(mode="json")}
                )
            elif ev_type in ("TRANSCRIPT_PARTIAL", "TRANSCRIPT_FINAL"):
                text = str(msg.get("text", ""))
                silence_ms = float(msg.get("silence_ms", 0.0))
                decision = classify_turn(text, silence_ms=silence_ms)
                if (
                    decision.should_interrupt_tutor
                    and sess.tutor_audio_state == TutorAudioState.SPEAKING
                ):
                    res = _ARBITER.interrupt_active_response(sess, reason=decision.kind.value)
                    await _broadcast(session_id, {"type": "interrupted", "data": res.model_dump()})
                if decision.should_trigger_response:
                    _SESSIONS.record_turn(session_id, "learner", text)
                    _ARBITER.submit(
                        SpeechRequestItem(
                            session_id=session_id,
                            source_type=SpeechSourceType.LEARNER_QUESTION,
                            priority=SpeechPriority.LEARNER_QUESTION,
                            text=text,
                        )
                    )
                    ctx = _SESSIONS.get_context(session_id)
                    env = _ARBITER.pop_next_valid(sess, ctx.context_version if ctx else 0, now_ms)
                    if env is not None:
                        await _broadcast(
                            session_id,
                            {"type": "speech_approved", "data": env.model_dump(mode="json")},
                        )
                await websocket.send_json({"type": "turn_decision", "data": decision.model_dump()})
            elif ev_type == "VISUAL_INTERVENTION":
                ctx = _SESSIONS.get_context(session_id)
                _ARBITER.submit(
                    SpeechRequestItem(
                        session_id=session_id,
                        source_type=SpeechSourceType.VISUAL_CORRECTION,
                        priority=SpeechPriority.VISUAL_CORRECTION,
                        text=str(msg.get("text", "")),
                        step_id=msg.get("step_id"),
                        required_context_version=ctx.context_version if ctx else 0,
                        expires_at_ms=now_ms + 8000.0,
                    )
                )
                env = _ARBITER.pop_next_valid(sess, ctx.context_version if ctx else 0, now_ms)
                if env is not None:
                    await _broadcast(
                        session_id,
                        {"type": "proactive_speech", "data": env.model_dump(mode="json")},
                    )
            elif ev_type == "PING":
                await websocket.send_json({"type": "pong", "ts": time.monotonic()})
    except WebSocketDisconnect:
        pass
    finally:
        _SOCKETS.get(session_id, set()).discard(websocket)
