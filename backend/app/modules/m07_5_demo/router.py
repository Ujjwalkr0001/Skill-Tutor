"""FastAPI router serving the live desktop tutor."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import ConfigurationError, ProviderError
from backend.app.modules.m07_5_demo.activity_tracker import ActivityTracker
from backend.app.modules.m07_5_demo import flight_recorder as flight
from backend.app.modules.m07_5_demo.procedural_verifier import (
    compare_procedural_states,
    generate_tutor_feedback,
)
from backend.app.modules.m07_5_demo.sarvam_adapters import (
    BULBUL_MODEL,
    LLM_MODEL,
    SAARAS_MODEL,
    generate_sarvam_reasoning_response,
    synthesize_sarvam_speech,
    transcribe_learner_audio,
)
from backend.app.modules.m07_5_demo.schemas import (
    ActivityStatus,
    DemoAskRequest,
    DemoAskResponse,
    DemoLesson,
    DemoObserveResponse,
    DemoSessionState,
    DemoSpeakRequest,
    DemoSpeakResponse,
    DemoTranscribeResponse,
)
from backend.app.modules.m07_5_demo.screen_observer import extract_screen_observations
from backend.app.modules.m07_5_demo.session_manager import DemoSessionManager

router = APIRouter(tags=["Module 7.5 - Checkpoint 2 Live Tutor MVP"])

_STATIC_DIR = Path(__file__).resolve().parent / "static"
# The live desktop flow is owned by checkpoint 3's persisted TeachingSession.
# This manager is retained only for explicitly injected legacy/test lessons.
_SESSION_MANAGER = DemoSessionManager()
_ACTIVITY_TRACKER = ActivityTracker()
# Speech-start prefetch cache: {session_id: (mono_ts, frame_hash, snapshot, id_map, id_text)}
_MAX_LIVE_CACHE_ENTRIES = 32
_PREFETCH_EVICT_AGE_S = 600.0
_PREFETCH_CACHE: dict[str, tuple[float, str, str, dict[str, dict[str, object]], str]] = {}
_PREFETCH_LUMA: dict[str, list[float]] = {}
_LAST_ANNOTATED_TARGET: dict[str, dict[str, object]] = {}
_PREFETCH_TASKS: dict[str, asyncio.Task[tuple[str, list[dict[str, object]], float, float]]] = {}
_PLAYBACK_ACKS: dict[str, dict[str, object]] = {}
_STT_WS_SESSIONS: set[str] = set()
_STT_WS_CONNS: dict[str, WebSocket] = {}


def _protected_live_sessions() -> set[str]:
    """
    Input:
        None (inspects active `_PREFETCH_TASKS` and `_STREAM_DELIVERY`).
    Processing:
        Collect session IDs that currently have an in-flight prefetch/grounding task
        or an active pending playback delivery record.
    Output:
        set[str]: Session IDs that must not be evicted by `_prune_live_caches()`.
    Edge Cases Considered:
        - Safe if `_STREAM_DELIVERY` has not yet been initialized.
    """
    protected = {sid for sid, task in _PREFETCH_TASKS.items() if not task.done()}
    stream_deliv = globals().get("_STREAM_DELIVERY")
    if isinstance(stream_deliv, dict):
        for key in stream_deliv:
            if isinstance(key, tuple) and len(key) >= 1 and key[0]:
                protected.add(str(key[0]))
    return protected


def _prune_live_caches() -> None:
    """
    Input:
        None (operates on module-level live tutor cache dictionaries).
    Processing:
        1. Evict prefetch cache entries (and matching luma fingerprints) older than
           `_PREFETCH_EVICT_AGE_S`, skipping sessions with in-flight tasks or active
           playback delivery.
        2. Drop completed or cancelled prefetch tasks from `_PREFETCH_TASKS`.
        3. Enforce FIFO entry cap `_MAX_LIVE_CACHE_ENTRIES` across live session caches
           without evicting protected active sessions.
    Output:
        None.
    Edge Cases Considered:
        - Safe if `_FREEFORM_LANG_STATE` or `_STREAM_DELIVERY` has not yet been initialized.
        - Never cancels active in-flight tasks or removes active playback state.
    """
    now_mono = time.monotonic()
    protected = _protected_live_sessions()
    stale_pf = [
        sid
        for sid, entry in _PREFETCH_CACHE.items()
        if sid not in protected and (not entry or (now_mono - float(entry[0])) > _PREFETCH_EVICT_AGE_S)
    ]
    for sid in stale_pf:
        _PREFETCH_CACHE.pop(sid, None)
        _PREFETCH_LUMA.pop(sid, None)

    done_tasks = [sid for sid, task in _PREFETCH_TASKS.items() if task.done()]
    for sid in done_tasks:
        _PREFETCH_TASKS.pop(sid, None)

    bounded_caches: list[dict[str, Any]] = [
        _PREFETCH_CACHE,
        _PREFETCH_LUMA,
        _LAST_ANNOTATED_TARGET,
        _PLAYBACK_ACKS,
    ]
    ff_store = globals().get("_FREEFORM_LANG_STATE")
    if isinstance(ff_store, dict):
        bounded_caches.append(ff_store)
    for cache in bounded_caches:
        if len(cache) <= _MAX_LIVE_CACHE_ENTRIES:
            continue
        evictable = [k for k in cache if k not in protected]
        overflow = len(cache) - _MAX_LIVE_CACHE_ENTRIES
        for key in evictable[:overflow]:
            cache.pop(key, None)


def _cancel_session_deliveries(session_id: str) -> None:
    """
    Input:
        session_id (str): Session identifier whose pending delivery timers should stop.
    Processing:
        Pop every `_STREAM_DELIVERY` entry for `session_id` and cancel its expiry timer.
    Output:
        None.
    Edge Cases Considered:
        - Safe if `_STREAM_DELIVERY` is absent or an entry has no timer handle.
    """
    stream_deliv = globals().get("_STREAM_DELIVERY")
    if not isinstance(stream_deliv, dict):
        return
    stale_keys = [k for k in stream_deliv if isinstance(k, tuple) and len(k) >= 1 and k[0] == session_id]
    for k in stale_keys:
        entry = stream_deliv.pop(k, None)
        if isinstance(entry, dict):
            timer = entry.get("expiry")
            if timer is not None:
                with contextlib.suppress(Exception):
                    timer.cancel()


def cleanup_live_session_state(session_id: str) -> None:
    """
    Input:
        session_id (str): Identifier of the session being stopped or reset.
    Processing:
        1. Cancel any active prefetch task belonging to `session_id`.
        2. Schedule closing any tracked STT WebSocket if an event loop is running.
        3. Cancel `_STREAM_DELIVERY` expiry timers and drop pending delivery records.
        4. Remove `session_id` from all live per-session caches.
    Output:
        None.
    Edge Cases Considered:
        - No-op when `session_id` is empty or absent from caches.
        - Prefer `cleanup_live_session_state_async()` in async handlers so tasks and
          WebSockets are awaited cleanly.
    """
    if not session_id:
        return
    task = _PREFETCH_TASKS.pop(session_id, None)
    if task is not None and not task.done():
        task.cancel()
    ws = _STT_WS_CONNS.pop(session_id, None)
    if ws is not None:
        with contextlib.suppress(RuntimeError):
            asyncio.get_running_loop().create_task(ws.close())
    _PREFETCH_CACHE.pop(session_id, None)
    _PREFETCH_LUMA.pop(session_id, None)
    _LAST_ANNOTATED_TARGET.pop(session_id, None)
    _PLAYBACK_ACKS.pop(session_id, None)
    _STT_WS_SESSIONS.discard(session_id)
    ff_store = globals().get("_FREEFORM_LANG_STATE")
    if isinstance(ff_store, dict):
        ff_store.pop(session_id, None)
    _cancel_session_deliveries(session_id)


async def cleanup_live_session_state_async(session_id: str) -> None:
    """
    Input:
        session_id (str): Identifier of the session being stopped or reset.
    Processing:
        1. Cancel and await any active prefetch task belonging to `session_id`.
        2. Close and await any active STT WebSocket connection for `session_id`.
        3. Cancel pending `_STREAM_DELIVERY` expiry timers and remove all per-session state.
    Output:
        None.
    Edge Cases Considered:
        - Suppresses cancellation and already-closed WebSocket errors cleanly.
        - No-op when `session_id` is empty.
    """
    if not session_id:
        return
    task = _PREFETCH_TASKS.pop(session_id, None)
    if task is not None:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    ws = _STT_WS_CONNS.pop(session_id, None)
    if ws is not None:
        with contextlib.suppress(Exception):
            await ws.close()
    _PREFETCH_CACHE.pop(session_id, None)
    _PREFETCH_LUMA.pop(session_id, None)
    _LAST_ANNOTATED_TARGET.pop(session_id, None)
    _PLAYBACK_ACKS.pop(session_id, None)
    _STT_WS_SESSIONS.discard(session_id)
    ff_store = globals().get("_FREEFORM_LANG_STATE")
    if isinstance(ff_store, dict):
        ff_store.pop(session_id, None)
    _cancel_session_deliveries(session_id)


def _write_latency_event(session_id: str, turn_id: str, event: str, **fields: object) -> None:
    """Append one sanitized client-side latency milestone to the turn trace."""
    flight.record(session_id, turn_id, event, source="router.py:_write_latency_event", speech_end_wall_ms=fields.get("speech_end_wall_ms"), **{k: v for k, v in fields.items() if k != "speech_end_wall_ms"})
    if not turn_id:
        return
    try:
        trace_dir = Path("data/latency_traces")
        trace_dir.mkdir(parents=True, exist_ok=True)
        row = {
            "record_type": "event",
            "ts": round(time.time(), 3),
            "session_id": session_id,
            "turn_id": turn_id,
            "event": event,
            **fields,
        }
        with (trace_dir / f"{session_id}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as exc:
        print(f"[LATENCY TRACE ERROR] {exc}", flush=True)


def _write_diag_frame(session_id: str, turn_id: str, stage: str, image_bytes: bytes) -> None:
    """Persist a per-turn frame only when diagnostic tracing is explicitly enabled."""
    if not turn_id or not image_bytes:
        return
    import os

    if os.getenv("TUTOR_DIAG_TRACE", "false").lower() != "true":
        return
    try:
        safe_session = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
        safe_turn = hashlib.sha256(turn_id.encode("utf-8")).hexdigest()[:16]
        frame_dir = Path("data/annotation_traces") / safe_session
        frame_dir.mkdir(parents=True, exist_ok=True)
        (frame_dir / f"{safe_turn}_{stage}.jpg").write_bytes(image_bytes)
    except Exception as exc:
        print(f"[ANNOTATION TRACE FRAME ERROR] {type(exc).__name__}", flush=True)


@router.websocket("/ws/demo/stt/{session_id}")
async def realtime_stt_proxy(websocket: WebSocket, session_id: str) -> None:
    """Proxy one browser session to Saaras v4 Realtime with REST fallback in the caller."""
    await websocket.accept()
    _STT_WS_SESSIONS.add(session_id)
    _STT_WS_CONNS[session_id] = websocket
    try:
        from backend.app.core.config import get_settings

        settings = get_settings()
        if settings.sarvam_api_key is None:
            await websocket.send_json({"event": "error", "is_fatal": True, "message": "stt_not_configured"})
            return
        import websockets

        upstream_url = (
            "wss://api.sarvam.ai/speech-to-text-realtime/ws?language_code=auto&model=saaras:v4"
            "&stream_type=fast&mode=codemix&endpointing=manual&encoding=linear16&sample_rate=16000"
        )
        async with websockets.connect(
            upstream_url,
            additional_headers={"api-subscription-key": settings.sarvam_api_key.get_secret_value()},
            ping_interval=20.0,
            ping_timeout=10.0,
            open_timeout=5.0,
        ) as upstream:
            async def relay_upstream() -> None:
                async for message in upstream:
                    await websocket.send_text(message if isinstance(message, str) else message.decode())

            relay = asyncio.create_task(relay_upstream())
            try:
                while True:
                    message = await websocket.receive()
                    if message.get("bytes") is not None:
                        await upstream.send(message["bytes"])
                    elif message.get("text") is not None:
                        event = json.loads(message["text"])
                        if event.get("event") in {"speech_start", "speech_end", "flush", "end", "ping"}:
                            await upstream.send(json.dumps(event))
            finally:
                relay.cancel()
                await asyncio.gather(relay, return_exceptions=True)
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    except Exception as exc:
        with contextlib.suppress(Exception):
            await websocket.send_json({"event": "error", "is_fatal": False, "message": type(exc).__name__})
    finally:
        if _STT_WS_CONNS.get(session_id) is websocket:
            _STT_WS_CONNS.pop(session_id, None)
        _STT_WS_SESSIONS.discard(session_id)


def _has_complete_prefetch(
    session_id: str,
    latest_bytes: bytes,
    max_age_s: float = 15.0,
    max_luma_diff: float = 0.015,
) -> tuple[bool, str, float, float]:
    """
    Input:
        session_id (str): Active session identifier.
        latest_bytes (bytes): Most recent screen frame bytes for luma comparison.
        max_age_s (float): Maximum allowed cache age in seconds.
        max_luma_diff (float): Maximum allowed 64x36 mean absolute luma drift.

    Processing:
        1. Reject missing cache entries and OCR-only entries lacking a Gemma snapshot.
        2. Require stored `_PREFETCH_LUMA` vector when comparing against `latest_bytes`.
        3. Validate cache age and luma similarity.

    Output:
        tuple[bool, str, float, float]: `(ok, reason, cache_age_s, luma_diff)`.

    Edge Cases Considered:
        - Explicitly rejects `warm-ocr`-only entries (`snapshot == ""`) so they never
          masquerade as fresh Gemma perception hits.
    """
    cached = _PREFETCH_CACHE.get(session_id)
    if cached is None:
        return False, "cache_missing", 999.0, 1.0
    pf_ts, _pf_hash, pf_snapshot, _id_map, _id_text = cached
    age_s = max(0.0, time.monotonic() - pf_ts)
    if not str(pf_snapshot or "").strip():
        return False, "ocr_only_cache_entry", age_s, 1.0
    pf_luma = _PREFETCH_LUMA.get(session_id)
    if not pf_luma:
        return False, "missing_prefetch_luma", age_s, 1.0
    if not latest_bytes:
        return False, "missing_current_frame", age_s, 1.0
    if age_s > max_age_s:
        return False, "prefetch_expired", age_s, 1.0
    diff = _luma_mad(pf_luma, _bytes_to_luma_64x36(latest_bytes))
    if diff >= max_luma_diff:
        return False, "screen_changed", age_s, diff
    return True, "ok", age_s, diff


# Only client-correlated streams wait for real playback. Legacy SSE clients may omit acks.
_PENDING_SNAPSHOTS: dict[str, dict[str, Any]] = {}
_SNAPSHOT_WRITERS: set[str] = set()
_STREAM_DELIVERY: dict[tuple[str, int], dict[str, Any]] = {}


def _register_delivery(session_id: str, seq: int, delivery: dict[str, Any]) -> None:
    """
    Input:
        Session, turn sequence and phrase delivery state.
    Processing:
        Retain one bounded-lived record until playback ends, is superseded or times out.
    Output:
        None.
    Edge Cases Considered:
        An abandoned renderer cannot retain outstanding turn state indefinitely.
    """
    for key, pending in list(_STREAM_DELIVERY.items()):
        if key[0] == session_id and key[1] < seq:
            pending["interrupted"] = True
            _finish_stream_delivery(*key)

    def expire() -> None:
        """
        Input:
            Original session, sequence and delivery object.
        Processing:
            Finalize only the delivery still owned by this timer.
        Output:
            None.
        Edge Cases Considered:
            Ignores replacement turns and completed playback.
        """
        if _STREAM_DELIVERY.get((session_id, seq)) is delivery:
            delivery["interrupted"] = True
            _finish_stream_delivery(session_id, seq)

    delivery["expiry"] = asyncio.get_running_loop().call_later(180, expire)
    _STREAM_DELIVERY[(session_id, seq)] = delivery


def _finish_stream_delivery(session_id: str, turn_seq: int) -> dict[str, Any] | None:
    """
    Input:
        Session and server turn sequence of a streamed reply.
    Processing:
        Reconcile generation completion with out-of-order phrase playback acknowledgements.
    Output:
        Commit one delivered decision or retain the played prefix on interruption.
    Edge Cases Considered:
        Ignore late duplicates and wait for all expected phrases before advancing.
    """
    from backend.app.modules.m12_checkpoint3.lesson_runtime import SESSION_MANAGER
    from backend.app.modules.m12_checkpoint3.session_memory import MemoryDeliveryStatus

    key = (session_id, turn_seq)
    delivery = _STREAM_DELIVERY.get(key)
    if delivery is None:
        return
    if delivery["interrupted"]:
        del _STREAM_DELIVERY[key]
        if timer := delivery.get("expiry"):
            timer.cancel()
        heard = " ".join(
            text for seq, text in delivery["phrases"].items() if seq in delivery["played"]
        )
        if heard:
            SESSION_MANAGER.record_conversation_turn(
                session_id,
                "",
                heard,
                turn_seq=turn_seq,
                event_id=f"{session_id}:partial:{turn_seq}",
                delivery_status=MemoryDeliveryStatus.INTERRUPTED,
                answers_pending=False,
            )
        return
    if delivery["decision"] is None or set(delivery["phrases"]) != delivery["played"]:
        return
    del _STREAM_DELIVERY[key]
    if timer := delivery.get("expiry"):
        timer.cancel()
    sess, advanced = SESSION_MANAGER.apply_pedagogical_decision(
        session_id, delivery["decision"], delivery["learner"], delivery["observation"],
        turn_seq, screen_evidence_current=bool(delivery.get("screen_current")),
    )
    if sess is not None:
        SESSION_MANAGER.mark_delivery_status(
            session_id,
            MemoryDeliveryStatus.PLAYBACK_COMPLETED,
            event_id=f"{session_id}:t{turn_seq}:T",
        )
        _queue_session_snapshot(sess)
        from backend.app.modules.m12_checkpoint3.router import _session_snapshot

        return {"advanced": advanced, "session": _session_snapshot(session_id)}
    return None


def _queue_session_snapshot(sess: Any) -> None:
    """
    Input:
        Current authoritative teaching session.
    Processing:
        Schedule a JSON snapshot using the existing shared Neon connection pool.
    Output:
        No blocking I/O on the audio path.
    Edge Cases Considered:
        Skip disabled or unavailable storage and report transient write failures.
    """
    from backend.app.core.config import get_settings
    from backend.app.modules.m12_checkpoint3 import live_retrieval
    from backend.app.modules.m12_checkpoint3.session_memory import (
        NeonSessionStore,
        is_durable_memory_enabled,
    )

    if not is_durable_memory_enabled():
        return
    store = live_retrieval.session_store(get_settings())
    if store is None:
        return
    sid = sess.session_id
    _PENDING_SNAPSHOTS[sid] = sess.model_dump(mode="json")
    if sid in _SNAPSHOT_WRITERS:
        return
    _SNAPSHOT_WRITERS.add(sid)

    async def persist() -> None:
        """
        Input:
            Captured session snapshot.
        Processing:
            Write using optimistic state-version checks.
        Output:
            None.
        Edge Cases Considered:
            Report database errors outside the audio response.
        """
        try:
            writer = NeonSessionStore(store)
            while sid in _PENDING_SNAPSHOTS:
                await writer.save_session(_PENDING_SNAPSHOTS.pop(sid))
        except Exception as exc:
            print(f"[M27 PERSIST WARN] {exc}", flush=True)
        finally:
            _SNAPSHOT_WRITERS.discard(sid)

    asyncio.create_task(persist())


@router.post("/api/v1/demo/playback-ack")
async def record_playback_ack(
    session_id: str = Form("desktop_live_call"),
    turn_id: str = Form(""),
    seq: int = Form(0),
    status: str = Form("playback_started"),
) -> dict[str, object]:
    """
    Input:
        session_id (str): Active session identifier.
        turn_id (str): Client turn / generation correlation ID.
        seq (int): Phrase sequence number acknowledged by Electron.
        status (str): One of `playback_started`, `playback_completed`, `interrupted`.

    Processing:
        1. Persist lightweight latest delivery status per session without DB writes.

    Output:
        dict[str, object]: Confirmation echoing stored acknowledgement status.

    Edge Cases Considered:
        - Normalizes unknown statuses to `unknown` rather than rejecting telemetry.
    """
    allowed = {"playback_started", "playback_completed", "interrupted"}
    norm_status = status if status in allowed else "unknown"
    _PLAYBACK_ACKS[session_id] = {
        "turn_id": turn_id,
        "seq": seq,
        "status": norm_status,
        "updated_at": round(time.time(), 3),
    }
    _prune_live_caches()
    result = {}
    if turn_id.isdecimal():
        turn_seq = int(turn_id)
        delivery = _STREAM_DELIVERY.get((session_id, turn_seq))
        if delivery is not None and seq in delivery["phrases"]:
            if norm_status == "playback_completed":
                delivery["played"].add(seq)
            elif norm_status == "interrupted":
                delivery["interrupted"] = True
            result = _finish_stream_delivery(session_id, turn_seq) or {}
    return {**result, "ok": True, "session_id": session_id, "seq": seq, "status": norm_status}


@router.post("/api/v1/demo/latency-event")
async def record_latency_event(
    session_id: str = Form("desktop_live_call"),
    turn_id: str = Form(""),
    event: str = Form(...),
    client_perf_ms: float | None = Form(None),
    speech_end_wall_ms: float | None = Form(None),
    stage: str | None = Form(None),
    duration_ms: float | None = Form(None),
    bytes: int | None = Form(None),
) -> dict[str, object]:
    """Persist a client milestone so one turn can be joined end-to-end."""
    allowed = {
        "speech_end",
        "final_transcript",
        "llm_first_token",
        "first_sentence",
        "tts_first_audio",
        "playback_start",
        "endpointing",
        "screen_capture",
        "retrieval",
        "ocr",
        "vision",
        "prism",
        "tts_connect",
    }
    if event not in allowed:
        return {"ok": False, "reason": "unknown_event"}
    _write_latency_event(
        session_id,
        turn_id,
        event,
        client_perf_ms=client_perf_ms,
        speech_end_wall_ms=speech_end_wall_ms,
        stage=stage,
        duration_ms=duration_ms,
        bytes=bytes,
    )
    return {"ok": True, "turn_id": turn_id, "event": event}


@router.post("/api/v1/demo/flow-event")
async def record_overlay_flow_event(
    session_id: str = Form(...), turn_id: str = Form(""),
    event: str = Form(...), details: str = Form("{}"),
    source: str = Form("overlay.js:unknown"),
    client_wall_ms: float | None = Form(None),
    speech_end_wall_ms: float | None = Form(None),
) -> dict[str, object]:
    """Merge desktop events into the same opt-in per-turn recorder."""
    if flight.enabled():
        try:
            payload = json.loads(details)
        except ValueError as exc:
            payload = {"parse_error": str(exc)}
        flight.record(session_id, turn_id or f"session-events-{session_id}", event, source=source,
                      at_ms=client_wall_ms, speech_end_wall_ms=speech_end_wall_ms,
                      details=payload)
    return {"ok": True}


@router.get("/api/v1/demo/flow-enabled")
async def flow_recorder_enabled() -> dict[str, bool]:
    return {"enabled": flight.enabled()}


@router.post("/api/v1/demo/speculative")
async def speculative_tutor_start(
    session_id: str = Form(...),
    transcript: str = Form(...),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """Warm a candidate 105B response; callers must discard it if final STT differs."""
    if not transcript.strip():
        return {"ok": False, "reason": "empty_transcript"}
    try:
        answer, latency_ms = await generate_sarvam_reasoning_response(
            settings,
            "You are a concise tutor. Do not advance a lesson step or claim verification.",
            transcript.strip(),
            max_tokens=120,
            timeout_seconds=8.0,
        )
        return {"ok": True, "session_id": session_id, "transcript": transcript.strip(), "answer": answer, "llm_ms": latency_ms}
    except Exception as exc:
        return {"ok": False, "reason": type(exc).__name__}


def _bytes_to_luma_64x36(image_bytes: bytes) -> list[float]:
    """
    Input:
        image_bytes (bytes): Raw JPEG/PNG frame bytes.

    Processing:
        1. Downscale to `64x36` grayscale float list in `[0.0, 1.0]` for robust
           prefetch-reuse comparison (ignores cursor blink, clock ticks, JPEG noise).

    Output:
        list[float]: 2304 grayscale floats (`[]` on decode error).

    Edge Cases Considered:
        - Never raises on empty/corrupt frames.
    """
    if not image_bytes:
        return []
    import io

    from PIL import Image

    try:
        im = (
            Image.open(io.BytesIO(image_bytes))
            .convert("L")
            .resize((64, 36), Image.Resampling.BILINEAR)
        )
        return [p / 255.0 for p in im.getdata()]
    except Exception:
        return []


def _luma_mad(a: list[float], b: list[float]) -> float:
    """
    Input:
        a (list[float]): First `64x36` luma vector.
        b (list[float]): Second `64x36` luma vector.

    Processing:
        1. Compute mean absolute difference between vectors.

    Output:
        float: Mean absolute diff in `[0.0, 1.0]` (`1.0` when incompatible/empty).

    Edge Cases Considered:
        - Safe on empty or mismatched lengths.
    """
    if not a or not b or len(a) != len(b):
        return 1.0
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


async def _synthesize_unified_tts(
    settings: AppSettings,
    text: str,
    language_code: str = "en-IN",
    timeout_seconds: float = 12.0,
) -> tuple[str, float, float, str, str, str]:
    """
    Input:
        settings (AppSettings): Application settings supplying `sarvam_api_key`.
        text (str): Clean spoken reply text.
        language_code (str): BCP-47 language code.
        timeout_seconds (float): Timeout guarding WebSocket synthesis.

    Processing:
        1. Synthesize through the single canonical voice (`bulbul:v4-flash` WS,
           speaker `SARVAM_TTS_V4_DEFAULT_SPEAKER` = `shubh_enhi_ads`).
        2. Log exact model, speaker, language, and latency on every clip.
        3. Only fall back to `bulbul:v3` REST on WebSocket failure (logged explicitly).

    Output:
        tuple[str, float, float, str, str, str]:
            `(audio_b64, ttfa_ms, total_ms, audio_mime, model_used, speaker_used)`.

    Edge Cases Considered:
        - Ensures all endpoints (`ask-live`, `check-action`, `/speak`, `observe`, `ask`)
          share the exact same configured voice persona.
    """
    from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
        SARVAM_TTS_STREAM_MODEL,
        SARVAM_TTS_V4_DEFAULT_SPEAKER,
        synthesize_bulbul_v4_ws,
    )

    last_ws_exc: Exception | None = None
    for attempt in range(2):
        try:
            b64, ttfa_ms, tot_ms, mime = await synthesize_bulbul_v4_ws(
                settings=settings,
                text=text,
                language_code=language_code,
                speaker=SARVAM_TTS_V4_DEFAULT_SPEAKER,
                timeout_seconds=timeout_seconds,
            )
            print(
                f"[TTS] model={SARVAM_TTS_STREAM_MODEL} speaker={SARVAM_TTS_V4_DEFAULT_SPEAKER} "
                f"lang={language_code} ttfa={ttfa_ms}ms total={tot_ms}ms",
                flush=True,
            )
            return (
                b64,
                ttfa_ms,
                tot_ms,
                mime,
                SARVAM_TTS_STREAM_MODEL,
                SARVAM_TTS_V4_DEFAULT_SPEAKER,
            )
        except Exception as ws_exc:
            last_ws_exc = ws_exc
            if attempt == 0:
                print(
                    f"[TTS RETRY] model={SARVAM_TTS_STREAM_MODEL} "
                    f"lang={language_code} reason={ws_exc}",
                    flush=True,
                )
    print(
        f"[TTS FALLBACK] model={settings.sarvam_tts_model} speaker={settings.sarvam_tts_speaker} "
        f"lang={language_code} voice_changed=True reason={last_ws_exc}",
        flush=True,
    )
    b64, tot_ms, _ = await synthesize_sarvam_speech(
        settings=settings, text=text, language_code=language_code, speaker=settings.sarvam_tts_speaker
    )
    return b64, tot_ms, tot_ms, "audio/wav", settings.sarvam_tts_model, settings.sarvam_tts_speaker


def _parse_overlay_regions(overlay_rect: str | None) -> list[list[float]]:
    """
    Input:
        overlay_rect (str | None): Optional JSON array of `[nx1, ny1, nx2, ny2]` rects
            representing HunarVerse's floating tutor window bounds.

    Processing:
        1. Parse JSON defensively and keep only valid normalized 4-float rects.

    Output:
        list[list[float]]: Validated normalized overlay regions (`[]` when absent/invalid).

    Edge Cases Considered:
        - Never raises on malformed form fields.
    """
    if not overlay_rect:
        return []
    import json

    try:
        parsed = json.loads(overlay_rect)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    valid: list[list[float]] = []
    for item in parsed:
        if isinstance(item, list) and len(item) == 4:
            try:
                x1, y1, x2, y2 = (float(v) for v in item)
                if 0.0 <= x1 < x2 <= 1.0 and 0.0 <= y1 < y2 <= 1.0:
                    valid.append([x1, y1, x2, y2])
            except Exception:
                continue
    return valid


@router.post("/api/v1/demo/check-action")
async def check_learner_action(
    session_id: str = Form(...),
    previous_instruction: str = Form(...),
    language: str = Form("en-IN"),
    screenshot: UploadFile = File(...),
    overlay_rect: str | None = Form(default=None),
    precomputed_transcript: str | None = Form(default=None),
    precomputed_det_lang: str | None = Form(default=None),
    precomputed_det_prob: float | None = Form(default=None),
    precomputed_stt_ms: float | None = Form(default=None),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str): Active learner session ID.
        previous_instruction (str): The action instruction assigned before `WAIT_ACTION`.
        language (str): Active teaching language BCP-47 code.
        screenshot (UploadFile): Settled screen frame captured after screen change.
        overlay_rect (str | None): Optional live normalized HunarVerse overlay bounds.
        settings (AppSettings): Injected application settings.

    Processing:
        1. Run `extract_word_boxes_full_2x()` locally + `filter_overlay_boxes()`.
        2. Evaluate the new screen state against `previous_instruction` with ONE bounded
           `SarvamGemmaVisionProvider` check (zero polling loop, respects existing guard).
        3. Validate highlight boxes strictly with `validate_grounding_box() == "GROUNDED"`.
        4. Synthesize Step 1 audio via existing Bulbul WS / v3 TTS path.

    Output:
        dict[str, object]: Spoken confirmation/correction, validated `steps`, `annotations`,
            `audio_base64`, `audio_mime`, and `next_mode`.

    Edge Cases Considered:
        - Returns empty payload cleanly if Sarvam key is absent or frame is empty.
    """
    if not _is_sarvam_configured(settings):
        return {"ok": False, "reason": "sarvam_not_configured"}
    raw = await screenshot.read()
    if not raw:
        return {"ok": False, "reason": "empty_frame"}

    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        build_indexed_word_boxes,
        extract_word_boxes_full_2x,
        filter_overlay_boxes,
        snap_label_to_exact_box,
        validate_grounding_box,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        build_language_prompt_instruction as _build_lang_inst,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        resolve_language_config as _resolve_lang_cfg,
    )
    from backend.app.modules.m12_checkpoint3.lesson_runtime import (
        SESSION_MANAGER as _CP3_SESSIONS,
    )
    from backend.app.providers.sarvam.gemma_vision_provider import (
        SarvamGemmaVisionProvider,
    )

    cp3_sess = _CP3_SESSIONS.get_session(session_id)
    lang_cfg = (
        cp3_sess.compiled_lesson_context.language_config
        if cp3_sess is not None
        else _resolve_lang_cfg(language)
    )
    effective_lang = lang_cfg.teaching_language
    lang_rule = _build_lang_inst(lang_cfg)
    overlay_regions = _parse_overlay_regions(overlay_rect)

    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
        w_boxes: list[dict[str, object]] = []
    else:
        w_boxes, _ = await extract_word_boxes_full_2x(raw)
    filt = filter_overlay_boxes(w_boxes, overlay_regions)
    id_map, id_text = build_indexed_word_boxes(filt, max_items=220)
    frame_hash = hashlib.sha256(raw).hexdigest()[:16]
    _PREFETCH_CACHE[session_id] = (time.monotonic(), frame_hash, "", id_map, id_text)
    _prune_live_caches()

    gemma = SarvamGemmaVisionProvider(settings=settings)
    try:
        from backend.app.modules.m12_checkpoint3.live_retrieval import (
            retrieve_live_context as _retrieve_live_ctx,
        )

        _chk_ctx_line = ""
        if cp3_sess is not None:
            _chk_cur = _CP3_SESSIONS.get_current_step(session_id)
            _chk_bundle = await _retrieve_live_ctx(
                session_id=session_id,
                objective_id=_chk_cur.step_id,
                query_text=f"{_chk_cur.objective} {previous_instruction}",
                compiled_context=cp3_sess.compiled_lesson_context.relevant_educational_context,
                source_ku_ids=cp3_sess.compiled_lesson_context.source_knowledge_unit_ids,
                graph_node_ids=cp3_sess.compiled_lesson_context.source_graph_node_ids,
                allow_remote=False,
            )
            _conds = "; ".join(_chk_cur.observable_completion_conditions[:4]) or "None listed"
            _chk_ctx_line = (
                f"Expected outcome: {_chk_cur.expected_post_state}. "
                f"Observable criteria: {_conds}. "
                f"Grounding: {_chk_bundle.status}. "
            )
        prompt = (
            f'The learner is working on this task: "{previous_instruction}". '
            f"{_chk_ctx_line}"
            "Judge the updated screen state honestly. Reply in EXACTLY 2 plain lines:\n"
            "VERDICT: <DONE|WRONG|PARTIAL|UNCLEAR>\n"
            f"SAY: <1 short natural sentence in {lang_rule}. "
            "If DONE, confirm briefly. If WRONG, say what is on screen and how to fix it. "
            "If PARTIAL, keep it minimal. If UNCLEAR, say you cannot confirm and ask learner.>"
        )
        answer, target_lbl, _coords, _ms, _pt, _ct = await gemma.ask_plain_two_line(
            image_bytes=raw,
            question=prompt,
            language=effective_lang,
            element_table=id_text,
        )
    finally:
        await gemma.close()

    annotations: list[dict[str, object]] = []
    for target_id in [
        x.strip()
        for x in (target_lbl or "").split(",")
        if x.strip() and x.strip().upper() != "NONE"
    ]:
        entry = id_map.get(target_id.upper())
        sbox = (
            [float(entry["nx1"]), float(entry["ny1"]), float(entry["nx2"]), float(entry["ny2"])]
            if entry is not None else None
        )
        ssrc = "WINOCR_EXACT" if entry is not None else "NONE"
        if (
            sbox is not None
            and ssrc.startswith("WINOCR")
            and validate_grounding_box(sbox, ssrc, label=str(entry.get("text", ""))) == "GROUNDED"
        ):
            badge = str(entry.get("text", target_id))[:24]
            annotations.append(
                {
                    "annotation_type": "HIGHLIGHT",
                    "badge_label": badge,
                    "normalized_box": {
                        "nx1": sbox[0],
                        "ny1": sbox[1],
                        "nx2": sbox[2],
                        "ny2": sbox[3],
                    },
                    "visual_style": {
                        "stroke": "#38bdf8",
                        "fill": "rgba(56, 189, 248, 0.20)",
                        "strokeWidth": 3,
                        "badgeLabel": badge,
                    },
                }
            )

    audio_b64: str | None = None
    audio_mime = "audio/mpeg"
    verdict = "UNCLEAR"
    advanced = False
    silent = False

    if answer:
        for ln in answer.splitlines():
            up = ln.strip().upper()
            if up.startswith("VERDICT:"):
                v_tok = up.split(":", 1)[1].strip()
                if v_tok in {"DONE", "WRONG", "PARTIAL", "UNCLEAR"}:
                    verdict = v_tok
        answer = " ".join(
            ln.strip()
            for ln in answer.splitlines()
            if not ln.strip().upper().startswith("VERDICT:")
        ).strip()

    if verdict == "PARTIAL":
        silent = True
    elif verdict == "DONE" and cp3_sess is not None:
        _CP3_SESSIONS.advance_step(session_id)
        advanced = True
        if cp3_sess.current_teaching_state.value != "LESSON_COMPLETED":
            nxt = _CP3_SESSIONS.get_current_step(session_id)
            if nxt.instruction:
                answer = f"{answer} {nxt.instruction}".strip()
    elif verdict == "WRONG" and cp3_sess is not None:
        _CP3_SESSIONS.record_correction(session_id, answer)

    if answer and not silent:
        audio_b64, _ttfa, _tot, audio_mime, _mdl, _spk = await _synthesize_unified_tts(
            settings=settings, text=answer, language_code=effective_lang
        )

    return {
        "ok": True,
        "verdict": verdict,
        "silent": silent,
        "advanced": advanced,
        "answer": "" if silent else answer,
        "annotations": [] if silent else annotations,
        "audio_base64": None if silent else audio_b64,
        "audio_mime": audio_mime,
        "next_mode": "WAIT_ACTION",
        "steps": (
            []
            if silent
            else [{"say": answer, "annotations": annotations, "next_mode": "WAIT_ACTION"}]
        ),
    }


@router.post("/api/v1/demo/warm-ocr")
async def warm_ocr_cache_on_screen_change(
    session_id: str = Form(...),
    screenshot: UploadFile = File(...),
    overlay_rect: str | None = Form(default=None),
) -> dict[str, object]:
    """
    Input:
        session_id (str): Active learner session ID.
        screenshot (UploadFile): Screen frame captured on screen change.
        overlay_rect (str | None): Optional live normalized HunarVerse overlay bounds.

    Processing:
        1. Compute `frame_hash`; return immediately if unchanged (`CACHE_HIT`, ~0ms).
        2. Run local `extract_word_boxes_full_2x()` (zero cloud/Gemma calls), filter
           overlay self-capture boxes, index IDs, and populate `_PREFETCH_CACHE`.

    Output:
        dict[str, object]: Cache status, `frame_hash`, `ocr_ms`, and `indexed_ids`.

    Edge Cases Considered:
        - Preserves existing Gemma snapshot text when updating OCR for the same frame.
    """
    raw = await screenshot.read()
    if not raw:
        return {"ok": False, "reason": "empty_frame"}
    frame_hash = hashlib.sha256(raw).hexdigest()[:16]
    existing = _PREFETCH_CACHE.get(session_id)
    if existing is not None and existing[1] == frame_hash:
        return {"ok": True, "status": "CACHE_HIT", "frame_hash": frame_hash}
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        build_indexed_word_boxes,
        extract_word_boxes_full_2x,
        filter_overlay_boxes,
    )

    overlay_regions = _parse_overlay_regions(overlay_rect)
    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
        w_boxes, w_ms = [], 0.0
    else:
        w_boxes, w_ms = await extract_word_boxes_full_2x(raw)
    filt = filter_overlay_boxes(w_boxes, overlay_regions)
    id_map, id_text = build_indexed_word_boxes(filt, max_items=220)
    prev_snap = existing[2] if existing is not None else ""
    _PREFETCH_CACHE[session_id] = (time.monotonic(), frame_hash, prev_snap, id_map, id_text)
    _prune_live_caches()
    print(
        f"[WARM OCR] session={session_id} hash={frame_hash} "
        f"raw={len(w_boxes)} filt={len(filt)} indexed={len(id_map)} ms={w_ms}",
        flush=True,
    )
    return {
        "ok": True,
        "status": "WARMED",
        "frame_hash": frame_hash,
        "ocr_ms": w_ms,
        "indexed_ids": len(id_map),
    }


@router.post("/api/v1/demo/prefetch-screen")
async def prefetch_screen_endpoint(
    session_id: str = Form(...),
    screenshot: UploadFile = File(...),
    overlay_rect: str | None = Form(default=None),
    client_turn_id: str = Form(default=""),
    precomputed_transcript: str | None = Form(default=None),
    precomputed_det_lang: str | None = Form(default=None),
    precomputed_det_prob: float | None = Form(default=None),
    precomputed_stt_ms: float | None = Form(default=None),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active learner session ID.
        screenshot (UploadFile):
            Screen frame captured when learner starts speaking (after 350ms debounce).
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Compute compact SHA-256 `frame_hash` for screen-change detection.
        2. Run `gemma4` snapshot AND native `Windows.Media.Ocr` (`winocr`) word-box
           extraction IN PARALLEL while the learner is still speaking.
        3. Index real word boxes as `B0, B1, ...` and store in `_PREFETCH_CACHE`.

    Output:
        dict[str, object]:
            Confirmation payload with measured snapshot & WinOCR latencies.

    Edge Cases Considered:
        - Returns gracefully without crashing if Sarvam credentials are missing.
    """
    if not _is_sarvam_configured(settings):
        return {"ok": False, "reason": "sarvam_not_configured"}
    raw = await screenshot.read()
    if not raw:
        return {"ok": False, "reason": "empty_frame"}

    frame_hash = hashlib.sha256(raw).hexdigest()[:16]
    overlay_regions = _parse_overlay_regions(overlay_rect)
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        build_indexed_word_boxes,
        extract_word_boxes_fast,
        filter_overlay_boxes,
    )
    from backend.app.providers.sarvam.gemma_vision_provider import SarvamGemmaVisionProvider

    gemma = SarvamGemmaVisionProvider(settings=settings)

    async def _run_prefetch_pair() -> tuple[str, list[dict[str, object]], float, float]:
        """
        Input:
            None (captures `raw` and `gemma` from enclosing request scope).

        Processing:
            1. Execute Gemma snapshot and WinOCR word-box extraction concurrently.

        Output:
            tuple[str, list[dict[str, object]], float, float]:
                `(snapshot_text, word_boxes, gemma_ms, winocr_ms)`.

        Edge Cases Considered:
            - Returns empty boxes cleanly on non-Windows hosts where `winocr` is absent.
        """
        if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
            snap_text, g_ms, _toks = await gemma.prefetch_screen_snapshot(raw)
            w_boxes, w_ms = [], 0.0
        else:
            (snap_text, g_ms, _toks), (w_boxes, w_ms) = await asyncio.gather(
                gemma.prefetch_screen_snapshot(raw),
                extract_word_boxes_fast(raw),
            )
        return snap_text, w_boxes, g_ms, w_ms

    task = asyncio.create_task(_run_prefetch_pair())
    _PREFETCH_TASKS[session_id] = task
    try:
        snapshot, w_boxes, g_ms, w_ms = await task
        raw_cnt = len(w_boxes)
        w_boxes = filter_overlay_boxes(w_boxes, overlay_regions)
        if overlay_regions:
            print(
                f"[OVERLAY FILTER:prefetch] regions={overlay_regions} "
                f"dropped={raw_cnt - len(w_boxes)} kept={len(w_boxes)}",
                flush=True,
            )
        id_map, id_text = build_indexed_word_boxes(w_boxes, max_items=220)
        _PREFETCH_CACHE[session_id] = (time.monotonic(), frame_hash, snapshot, id_map, id_text)
        _PREFETCH_LUMA[session_id] = _bytes_to_luma_64x36(raw)
        _prune_live_caches()
        print(
            f"[PREFETCH] session={session_id} hash={frame_hash} "
            f"gemma={g_ms}ms winocr={w_ms}ms indexed_ids={len(id_map)}",
            flush=True,
        )
        _write_latency_event(
            session_id,
            client_turn_id,
            "vision",
            server_elapsed_ms=g_ms,
            stage="speech_start_prefetch",
        )
        _write_latency_event(
            session_id,
            client_turn_id,
            "ocr",
            server_elapsed_ms=w_ms,
            stage="speech_start_prefetch",
        )
        return {
            "ok": True,
            "frame_hash": frame_hash,
            "gemma_ms": g_ms,
            "winocr_ms": w_ms,
            "indexed_ids": len(id_map),
        }
    except Exception as exc:
        print(f"[PREFETCH] session={session_id} ERROR: {exc}", flush=True)
        flight.record(session_id, client_turn_id, "prefetch_exception", error=exc)
        return {"ok": False, "error": str(exc)}
    finally:
        if _PREFETCH_TASKS.get(session_id) is task:
            _PREFETCH_TASKS.pop(session_id, None)
        await gemma.close()


def _is_sarvam_configured(settings: AppSettings) -> bool:
    """
    Input:
        settings (AppSettings):
            Application settings.

    Processing:
        1. Return True when a non-empty `SARVAM_API_KEY` is configured.

    Output:
        bool:
            Whether Sarvam credentials are present.

    Edge Cases Considered:
        - Never exposes the secret value.
    """
    return settings.sarvam_api_key is not None and bool(
        settings.sarvam_api_key.get_secret_value().strip()
    )


@router.get("/demo", include_in_schema=False)
async def serve_demo_page() -> FileResponse:
    """
    Input:
        None.

    Processing:
        1. Serve the single-page Checkpoint 2 HTML application.

    Output:
        FileResponse:
            `static/index.html` response.

    Edge Cases Considered:
        - Keeps frontend self-contained with zero Node build step required.
    """
    return FileResponse(_STATIC_DIR / "index.html")


@router.get("/demo/static/{filename}", include_in_schema=False)
async def serve_demo_static(filename: str) -> FileResponse:
    """
    Input:
        filename (str):
            Requested static asset filename (`styles.css` or `app.js`).

    Processing:
        1. Restrict to an explicit allowlist to prevent path traversal.
        2. Return requested static file.

    Output:
        FileResponse:
            CSS or JS asset response.

    Edge Cases Considered:
        - Rejects arbitrary paths outside allowlist.
    """
    allowed = {"styles.css", "app.js"}
    if filename not in allowed:
        return JSONResponse(status_code=404, content={"error": "Asset not found."})  # type: ignore[return-value]
    return FileResponse(_STATIC_DIR / filename)


@router.get("/api/v1/demo/health")
async def demo_health(
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Report real configuration status for Bulbul TTS, Saaras STT, Sarvam LLM,
           and local RapidOCR perception.

    Output:
        dict[str, object]:
            Honest readiness status map without leaking secrets.

    Edge Cases Considered:
        - Never reports `READY` when `SARVAM_API_KEY` is absent.
    """
    configured = _is_sarvam_configured(settings)
    return {
        "status": "ok",
        "sarvam_configured": configured,
        "products": {
            "bulbul_tts": {"model": BULBUL_MODEL, "configured": configured},
            "saaras_stt": {"model": SAARAS_MODEL, "configured": configured},
            "sarvam_llm": {"model": LLM_MODEL, "configured": configured},
            "ocr": {"model": "rapidocr-onnxruntime", "configured": True},
        },
    }


@router.get("/api/v1/demo/lesson", response_model=DemoLesson)
async def get_demo_lesson() -> DemoLesson:
    """
    Input:
        None.

    Processing:
        1. Return the explicitly labeled legacy demonstration lesson.

    Output:
        DemoLesson:
            Lesson metadata and steps backed by Module 6 ExpectedStates.

    Edge Cases Considered:
        - Explicitly identifies `source_label` as `DEMO_FIXTURE`.
    """
    return _SESSION_MANAGER.get_lesson()


@router.post("/api/v1/demo/session/start", response_model=DemoSessionState)
async def start_demo_session(language: str = "hi-IN") -> DemoSessionState:
    """
    Input:
        language (str):
            Preferred teaching language code (`hi-IN` or `en-IN`).

    Processing:
        1. Create and return a new in-memory demo tutoring session.

    Output:
        DemoSessionState:
            Newly created session state.

    Edge Cases Considered:
        - Defaults to Hindi (`hi-IN`) for Checkpoint 2 demonstration.
    """
    return _SESSION_MANAGER.start_session(language=language)


@router.post("/api/v1/demo/observe", response_model=DemoObserveResponse)
async def observe_screen(
    session_id: str = Form(...),
    language: str = Form("hi-IN"),
    synthesize_audio: bool = Form(True),
    screenshot: UploadFile = File(...),
    settings: AppSettings = Depends(get_app_settings),
) -> DemoObserveResponse:
    """
    Input:
        session_id (str):
            Active session identifier.
        language (str):
            Learner preferred teaching language (`hi-IN` or `en-IN`).
        synthesize_audio (bool):
            Whether to synthesize live Sarvam Bulbul v3 speech for the response.
        screenshot (UploadFile):
            Actual screen frame captured via browser `getDisplayMedia()` + Canvas.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Read screenshot bytes (bounded to 8 MB) and run real local RapidOCR
           in a worker thread so the asyncio event loop stays responsive.
        2. Compare `ObservedState` against the trusted session's current `ExpectedState`.
        3. Generate concise native-language feedback via live Sarvam LLM
           (`sarvam-105b-conversations`).
        4. If `synthesize_audio=True`, call live Sarvam Bulbul v3 TTS (`bulbul:v3`).
        5. Advance session step ONLY when verdict is `CORRECT`.
        6. Record every actual provider latency in `_ACTIVITY_TRACKER`.

    Output:
        DemoObserveResponse:
            Dynamic observation, verdict, feedback, optional WAV base64, and real activities.

    Edge Cases Considered:
        - Never trusts frontend-supplied ExpectedState.
        - Never persists screenshots to disk.
        - Returns honest `FAILED` activity if Sarvam TTS errors rather than faking success.
    """
    t_total = time.perf_counter()
    session = _SESSION_MANAGER.get_or_create_session(session_id, language=language)
    session.language = language
    current_step = _SESSION_MANAGER.get_current_step(session)

    image_bytes = await screenshot.read()
    observed = await asyncio.to_thread(extract_screen_observations, image_bytes, session_id)
    _ACTIVITY_TRACKER.record(
        session_id=session_id,
        provider_name=observed.provider_name,
        product_name="Ribbon OCR",
        model_identifier=observed.model_identifier,
        operation="OBSERVE_SCREEN",
        status=ActivityStatus.COMPLETED,
        latency_ms=observed.ocr_latency_ms,
        output_preview=observed.current_application_state,
    )

    verification = compare_procedural_states(current_step.expected_state, observed)
    feedback = await generate_tutor_feedback(
        settings=settings,
        step=current_step,
        observed=observed,
        verification=verification,
        language=language,
    )
    _ACTIVITY_TRACKER.record(
        session_id=session_id,
        provider_name=feedback.reasoning_provider,
        product_name="Sarvam LLM",
        model_identifier=feedback.reasoning_model,
        operation="GENERATE_FEEDBACK",
        status=(
            ActivityStatus.COMPLETED
            if feedback.reasoning_provider == "Sarvam AI"
            else ActivityStatus.UNAVAILABLE
        ),
        latency_ms=feedback.reasoning_latency_ms,
        language=language,
        output_preview=feedback.spoken_feedback,
    )

    audio_b64: str | None = None
    tts_latency_ms: float | None = None
    if synthesize_audio and _is_sarvam_configured(settings):
        try:
            audio_b64, tts_latency_ms, _req_id = await synthesize_sarvam_speech(
                settings=settings,
                text=feedback.spoken_feedback,
                language_code=language,
                speaker=settings.sarvam_tts_speaker,
            )
            _ACTIVITY_TRACKER.record(
                session_id=session_id,
                provider_name="Sarvam AI",
                product_name="Bulbul TTS",
                model_identifier=BULBUL_MODEL,
                operation="SYNTHESIZE_FEEDBACK",
                status=ActivityStatus.COMPLETED,
                latency_ms=tts_latency_ms,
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

    session.last_observed_state = observed
    session.last_verification = verification
    session.last_feedback = feedback

    next_step = current_step
    if feedback.advance_step:
        next_step = _SESSION_MANAGER.advance_step(session)

    total_ms = round((time.perf_counter() - t_total) * 1000, 1)
    return DemoObserveResponse(
        session=session,
        current_step=next_step,
        observed_state=observed,
        verification=verification,
        feedback=feedback,
        audio_base64=audio_b64,
        tts_latency_ms=tts_latency_ms,
        total_latency_ms=total_ms,
        activities=_ACTIVITY_TRACKER.list_recent(session_id),
    )


@router.post("/api/v1/demo/speak", response_model=DemoSpeakResponse)
async def speak_text(
    request: DemoSpeakRequest,
    settings: AppSettings = Depends(get_app_settings),
) -> DemoSpeakResponse:
    """
    Input:
        request (DemoSpeakRequest):
            Text, language, speaker, and session ID.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Call live Sarvam Bulbul v3 TTS API and record real measured latency.

    Output:
        DemoSpeakResponse:
            Base64 WAV audio and synthesis metadata.

    Edge Cases Considered:
        - Records FAILED status cleanly when API fails.
    """
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        contains_json_fragment,
        decode_structured_speech,
        looks_like_structured_reply,
    )

    tts_text = request.text
    if contains_json_fragment(tts_text) and not looks_like_structured_reply(tts_text):
        raise HTTPException(status_code=422, detail="speech_parse_failed")
    if looks_like_structured_reply(tts_text):
        structured = decode_structured_speech(tts_text)
        if structured is None or not str(structured.get("speech") or "").strip():
            print("[SPEECH JSON PARSE FAILURE] source=demo_speak", flush=True)
            raise HTTPException(status_code=422, detail="speech_parse_failed")
        tts_text = str(structured["speech"]).strip()
    if contains_json_fragment(tts_text):
        raise HTTPException(status_code=422, detail="speech_parse_failed")
    print(
        f"[SPEECH TRACE] raw_llm=not_applicable learner_speech={tts_text[:300]!r} "
        f"tts_input={tts_text[:300]!r} source=demo_speak",
        flush=True,
    )
    audio_b64, _ttfa, latency_ms, _mime, tts_mdl, tts_spk = await _synthesize_unified_tts(
        settings=settings,
        text=tts_text,
        language_code=request.language,
    )
    _ACTIVITY_TRACKER.record(
        session_id=request.session_id,
        provider_name="Sarvam AI",
        product_name="Bulbul TTS",
        model_identifier=tts_mdl,
        operation="SYNTHESIZE_SPEECH",
        status=ActivityStatus.COMPLETED,
        latency_ms=latency_ms,
        language=request.language,
        output_preview=tts_text,
    )
    print(
        f"[SPEAK] model={tts_mdl} speaker={tts_spk} mime={_mime} b64_len={len(audio_b64 or '')}",
        flush=True,
    )
    return DemoSpeakResponse(
        audio_base64=audio_b64,
        audio_mime_type=_mime,
        model_identifier=tts_mdl,
        speaker=tts_spk,
        language=request.language,
        latency_ms=latency_ms,
        request_id=None,
    )


@router.post("/api/v1/demo/transcribe", response_model=DemoTranscribeResponse)
async def transcribe_audio(
    session_id: str = Form(...),
    language: str = Form("hi-IN"),
    audio: UploadFile = File(...),
    settings: AppSettings = Depends(get_app_settings),
) -> DemoTranscribeResponse:
    """
    Input:
        session_id (str):
            Active session ID.
        language (str):
            Expected BCP-47 language code.
        audio (UploadFile):
            Recorded short microphone clip from browser MediaRecorder.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Read audio bytes and invoke live Sarvam Saaras v4 STT API.
        2. Record real latency and transcript preview in `_ACTIVITY_TRACKER`.

    Output:
        DemoTranscribeResponse:
            Recognized transcript, language metadata, latency, and activity entry.

    Edge Cases Considered:
        - Supports Hindi/Hinglish code-mixed questions cleanly via `mode='codemix'`.
    """
    audio_bytes = await audio.read()
    filename = audio.filename or "question.webm"
    ctype = audio.content_type or "audio/webm"
    transcript, det_lang, prob, latency_ms = await transcribe_learner_audio(
        settings=settings,
        audio_bytes=audio_bytes,
        filename=filename,
        content_type=ctype,
        language_code=language,
    )
    print(
        f"[LIVE DEBUG: STT] session={session_id} lang={det_lang or language} "
        f"ms={latency_ms} transcript={transcript!r}",
        flush=True,
    )
    session = _SESSION_MANAGER.get_or_create_session(session_id, language=language)
    session.last_transcript = transcript
    activity = _ACTIVITY_TRACKER.record(
        session_id=session_id,
        provider_name="Sarvam AI",
        product_name="Saaras STT",
        model_identifier=SAARAS_MODEL,
        operation="TRANSCRIBE_QUESTION",
        status=ActivityStatus.COMPLETED,
        latency_ms=latency_ms,
        language=det_lang or language,
        output_preview=transcript,
    )
    return DemoTranscribeResponse(
        transcript=transcript,
        language_code=det_lang,
        language_probability=prob,
        latency_ms=latency_ms,
        model_identifier=SAARAS_MODEL,
        activity=activity,
    )


@router.post("/api/v1/demo/ask", response_model=DemoAskResponse)
async def ask_tutor(
    request: DemoAskRequest,
    settings: AppSettings = Depends(get_app_settings),
) -> DemoAskResponse:
    """
    Input:
        request (DemoAskRequest):
            Learner question (typed or transcribed by Saaras STT).
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Ground the prompt in the session's active step and last observation.
        2. Call live Sarvam LLM (`sarvam-105b-conversations`) for a crisp 1–2 sentence answer.
        3. Optionally synthesize spoken Hindi/English reply via live Sarvam Bulbul v3 TTS.

    Output:
        DemoAskResponse:
            Answer text, optional WAV base64 audio, real latencies, and activity log.

    Edge Cases Considered:
        - Keeps learner grounded in the current practical step.
    """
    from backend.app.modules.m12_checkpoint3.lesson_runtime import SESSION_MANAGER as _CP3_SESSIONS
    flight_turn_id = uuid.uuid4().hex if flight.enabled() else ""
    flight.record(request.session_id, flight_turn_id, "trigger", trigger="typed", endpoint="/api/v1/demo/ask", question=request.question)

    cp3_sess = _CP3_SESSIONS.get_session(request.session_id)
    if cp3_sess is None:
        return DemoAskResponse(
            question=request.question,
            answer="Please provide a learning goal before we begin.",
            reasoning_model="session-guard",
            reasoning_latency_ms=0.0,
            activities=_ACTIVITY_TRACKER.list_recent(request.session_id),
        )
    step = _CP3_SESSIONS.get_current_step(request.session_id)
    observed = cp3_sess.current_observed_state or {}
    obs_summary = str(observed.get("screen_summary") or "No current screen evidence.")
    visible_ctx = ", ".join(str(v) for v in observed.get("ocr_labels", [])[:100]) or "EMPTY"
    from backend.app.modules.m12_checkpoint3.language_config import (
        build_language_prompt_instruction as _build_lang_inst,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        resolve_language_config as _resolve_lang_cfg,
    )

    _ask_lang_cfg = _resolve_lang_cfg(request.language)
    lang_desc = _build_lang_inst(_ask_lang_cfg)
    system_prompt = (
        f"You are HunarVerse AI, a truthful live tutor. "
        f"Answer strictly from the current lesson, expected screen result, and visible "
        f"screen evidence. If the evidence is insufficient, say so and do not claim "
        f"that the step is complete. Reply in 1-2 short natural sentences. "
        f"Language rule: {lang_desc}"
    )
    user_prompt = (
        f"Current instruction: {step.instruction}\n"
        f"Expected screen result: {step.expected_post_state}\n"
        f"Observed screen summary: {obs_summary}\n"
        f"Actual OCR visible text: {visible_ctx}\n"
        f"Learner question: {request.question}"
    )
    flight.record(request.session_id, flight_turn_id, "session", lesson_title=cp3_sess.compiled_lesson_context.lesson_title, step_id=step.step_id, language=request.language)
    flight.record(request.session_id, flight_turn_id, "llm_request", model=settings.sarvam_text_model, system_prompt=system_prompt, user_prompt=user_prompt, streaming=False)

    print("\n================ [LIVE DEBUG: /api/v1/demo/ask] ================", flush=True)
    print(f"[1. SESSION ID]     : {request.session_id}", flush=True)
    print(f"[2. STT QUESTION]   : {request.question}", flush=True)
    print(f"[3. CURRENT STEP]   : {step.step_id}", flush=True)
    print(f"[4. OCR RAW TEXT]   : {visible_ctx}", flush=True)
    print(f"[5. LLM USER PROMPT]:\n{user_prompt}", flush=True)

    answer, llm_ms = await generate_sarvam_reasoning_response(
        settings=settings,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_tokens=140,
        timeout_seconds=15.0,
    )
    flight.record(request.session_id, flight_turn_id, "llm_response", raw_response=answer, duration_ms=llm_ms)
    print(f"[6. LLM OUTPUT]     : {answer} ({llm_ms} ms)", flush=True)
    _ACTIVITY_TRACKER.record(
        session_id=request.session_id,
        provider_name="Sarvam AI",
        product_name="Sarvam LLM",
        model_identifier=LLM_MODEL,
        operation="ANSWER_QUESTION",
        status=ActivityStatus.COMPLETED,
        latency_ms=llm_ms,
        language=request.language,
        output_preview=answer,
    )

    audio_b64: str | None = None
    tts_ms: float | None = None
    if request.synthesize_audio and _is_sarvam_configured(settings):
        print(f"[7. TTS INPUT]      : {answer} (lang={request.language})", flush=True)
        audio_b64, tts_ms, _ = await synthesize_sarvam_speech(
            settings=settings,
            text=answer,
            language_code=request.language,
            speaker=settings.sarvam_tts_speaker,
        )
        print(f"[8. TTS RESULT]     : wav_b64_len={len(audio_b64)} ({tts_ms} ms)", flush=True)
        session.last_audio_base64 = audio_b64
        _ACTIVITY_TRACKER.record(
            session_id=request.session_id,
            provider_name="Sarvam AI",
            product_name="Bulbul TTS",
            model_identifier=BULBUL_MODEL,
            operation="SYNTHESIZE_ANSWER",
            status=ActivityStatus.COMPLETED,
            latency_ms=tts_ms,
            language=request.language,
            output_preview=answer,
        )
    print("================================================================\n", flush=True)

    return DemoAskResponse(
        question=request.question,
        answer=answer,
        audio_base64=audio_b64,
        reasoning_model=LLM_MODEL,
        reasoning_latency_ms=llm_ms,
        tts_latency_ms=tts_ms,
        activities=_ACTIVITY_TRACKER.list_recent(request.session_id),
    )


@router.post("/api/v1/demo/ask-live-stream")
async def ask_live_tutor_stream(
    request: Request,
    session_id: str = Form("desktop_live_call"),
    client_turn_id: str = Form(""),
    client_speech_end_perf_ms: float | None = Form(None),
    client_speech_end_wall_ms: float | None = Form(None),
    precomputed_transcript: str | None = Form(None),
    language: str = Form("en-IN"),
    overlay_rect: str | None = Form(None),
    audio: UploadFile = File(...),
    frame_start: UploadFile | None = File(None),
    frame_end: UploadFile | None = File(None),
    settings: AppSettings = Depends(get_app_settings),
) -> StreamingResponse:
    """
    Input:
        request (Request): FastAPI request for disconnect/cancellation detection.
        session_id (str): Active teaching session identifier.
        language (str): Default teaching language BCP-47 code.
        overlay_rect (str | None): Normalized floating overlay exclusion rectangle(s).
        audio (UploadFile): Learner voice audio blob.
        frame_start (UploadFile | None): Optional frame captured at speech onset.
        frame_end (UploadFile | None): Optional frame captured at speech end.
        settings (AppSettings): Validated application settings.

    Processing:
        1. Check `LIVE_STREAMING_ENABLED` feature flag; emit fallback signal if disabled.
        2. Run STT (`saaras:v4`), resolve dynamic language state, select cached prefetch
           screen snapshot, and run selective scoped `retrieve_live_context()`.
        3. Stream Sarvam-105B SSE tokens through `IncrementalTutorStreamParser`,
           synthesizing and emitting each validated `phrase` event with complete playable
           Bulbul v4 WS audio immediately (before full LLM generation completes).
        4. Emit typed `done` event after committing `apply_pedagogical_decision()`.

    Output:
        StreamingResponse: `text/event-stream` with `meta`, `phrase`, `done`, or `error` events.

    Edge Cases Considered:
        - Preserves `/api/v1/demo/ask-live` untouched as fallback.
        - Sets `fallback_allowed=False` once any phrase has been emitted (no duplicate replay).
        - Stops immediately on client disconnect (`request.is_disconnected()`).
    """
    import os as _os

    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
        IncrementalTutorStreamParser,
        contains_json_fragment,
        stream_sarvam_105b_sse,
    )
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        validate_grounding_box as _val_box,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        SUPPORTED_LANGUAGES as _SUPPORTED_LANGS,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        build_language_prompt_instruction as _build_lang_inst,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        normalize_language_code as _norm_lang,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        resolve_language_config as _resolve_lang_cfg,
    )
    from backend.app.modules.m12_checkpoint3.lesson_runtime import (
        SESSION_MANAGER as _CP3_SESSIONS,
    )
    from backend.app.modules.m12_checkpoint3.live_retrieval import (
        build_production_vector_fn as _build_prod_vec_fn,
    )
    from backend.app.modules.m12_checkpoint3.live_retrieval import (
        retrieve_live_context as _retrieve_live_ctx,
    )
    from backend.app.modules.m12_checkpoint3.live_retrieval import (
        should_query_remote_retrieval as _should_remote_ret,
    )
    from backend.app.modules.m12_checkpoint3.pedagogy import (
        build_persistent_tutor_system_prompt as _build_ped_prompt,
    )
    from backend.app.modules.m12_checkpoint3.pedagogy import (
        parse_pedagogical_output as _parse_ped_output,
    )

    audio_bytes = await audio.read()
    filename = audio.filename or "q.webm"
    ctype = audio.content_type or "audio/webm"
    end_bytes = await frame_end.read() if frame_end is not None else b""
    start_bytes = await frame_start.read() if frame_start is not None else b""
    latest_bytes = end_bytes or start_bytes
    flight.record(session_id, client_turn_id, "trigger", trigger="mic", endpoint="/api/v1/demo/ask-live-stream", frame_source="end" if end_bytes else "start" if start_bytes else "none", frame_bytes=len(latest_bytes))
    _write_diag_frame(session_id, client_turn_id, "start", start_bytes)
    _write_diag_frame(session_id, client_turn_id, "end", end_bytes)
    start_bytes = b""
    end_bytes = b""

    def _sse(event_obj: dict[str, object]) -> str:
        """
        Input:
            event_obj (dict[str, object]): Serializable event payload.

        Processing:
            1. Encode payload as compact UTF-8 SSE `data:` frame.

        Output:
            str: SSE frame ending with blank line.

        Edge Cases Considered:
            - Uses `ensure_ascii=False` so Indic scripts stream without bloat.
        """
        return f"data: {json.dumps(event_obj, ensure_ascii=False)}\n\n"

    async def _gen() -> Any:
        """
        Input:
            None (captures uploaded media & settings from request closure).

        Processing:
            1. Yield `meta`, ordered `phrase` (with audio + grounded annotations), and `done`.
            2. Commit pedagogical state once after stream completes cleanly.

        Output:
            AsyncIterator[str]: SSE frames.

        Edge Cases Considered:
            - Never yields `fallback_allowed=True` after partial speech delivery.
        """
        nonlocal audio_bytes, latest_bytes
        if not latest_bytes:
            flight.record(session_id, client_turn_id, "capture_required", reason="no_captured_frame", endpoint="ask-live-stream")
            yield _sse({"type": "error", "detail": "screen_capture_required", "fallback_allowed": False})
            return
        if _os.getenv("LIVE_STREAMING_ENABLED", "true").lower() == "false":
            yield _sse({
                "type": "error",
                "detail": "streaming_disabled",
                "fallback_reason": "streaming_disabled",
                "fallback_allowed": True,
            })
            return

        t0 = time.perf_counter()

        _write_latency_event(
            session_id,
            client_turn_id,
            "speech_end",
            client_perf_ms=client_speech_end_perf_ms,
            speech_end_wall_ms=client_speech_end_wall_ms,
        )
        flight.record(session_id, client_turn_id, "speech_end", speech_end_wall_ms=client_speech_end_wall_ms)

        def _ts() -> str:
            """
            Input:
                None (reads closure `t0` start time).

            Processing:
                1. Compute elapsed seconds since turn start.

            Output:
                str: Formatted elapsed timestamp like `T+0.42s`.

            Edge Cases Considered:
                - Clamps to non-negative float.
            """
            return f"T+{max(0.0, time.perf_counter() - t0):.2f}s"

        emitted_count = 0
        turn_seq = 0
        open_voice = None
        terminal = "cancelled"
        try:
            if precomputed_transcript and precomputed_transcript.strip():
                transcript, det_lang, det_prob, stt_ms = (
                    precomputed_transcript.strip(),
                    None,
                    None,
                    0.0,
                )
                print(f"[{_ts()}] [STT] path=realtime_ws", flush=True)
                flight.record(session_id, client_turn_id, "stt", path="realtime_ws", final_transcript=transcript)
            else:
                transcript, det_lang, det_prob, stt_ms = await transcribe_learner_audio(
                    settings=settings,
                    audio_bytes=audio_bytes,
                    filename=filename,
                    content_type=ctype,
                    language_code="unknown",
                )
                print(f"[{_ts()}] [STT] path=rest_fallback", flush=True)
                flight.record(session_id, client_turn_id, "stt", path="rest_fallback", reason="no_confirmed_realtime_transcript", final_transcript=transcript, duration_ms=stt_ms)
            audio_bytes = b""
            if not transcript:
                terminal = "empty_transcript"
                yield _sse({"type": "done", "session_id": session_id, "transcript": ""})
                return

            _write_latency_event(
                session_id,
                client_turn_id,
                "final_transcript",
                server_elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
            )

            cp3_sess = _CP3_SESSIONS.get_session(session_id)
            turn_seq = (
                _CP3_SESSIONS.allocate_turn_seq(session_id, client_turn_id, transcript)
                if cp3_sess is not None
                else 0
            )
            _ff_store = globals().setdefault("_FREEFORM_LANG_STATE", {})
            if cp3_sess is not None:
                active_lang_cfg = cp3_sess.compiled_lesson_context.language_config
            else:
                active_lang_cfg = _ff_store.get(session_id) or _resolve_lang_cfg(language)
                _ff_store[session_id] = active_lang_cfg
            effective_lang = active_lang_cfg.teaching_language
            flight.record(session_id, client_turn_id, "session", lesson_title=cp3_sess.compiled_lesson_context.lesson_title if cp3_sess else None, step_id=_CP3_SESSIONS.get_current_step(session_id).step_id if cp3_sess else None, language=effective_lang)
            lang_desc = _build_lang_inst(active_lang_cfg)

            # Prefetch runs during speech. Never hold the audio critical path for it.
            inflight = _PREFETCH_TASKS.get(session_id)
            if inflight is not None and not inflight.done():
                print(f"[{_ts()}] [PREFETCH NONBLOCKING] session={session_id}", flush=True)

            pf_ok, pf_reason, cache_age, pf_diff = _has_complete_prefetch(
                session_id=session_id,
                latest_bytes=latest_bytes,
                max_age_s=15.0,
                max_luma_diff=0.015,
            )
            flight.record(session_id, client_turn_id, "screen_snapshot", valid=pf_ok, reason=pf_reason, age_s=cache_age, luma_diff=pf_diff, frame_hash=hashlib.sha256(latest_bytes).hexdigest()[:16] if latest_bytes else None)
            if not pf_ok:
                print(
                    f"[{_ts()}] [PREFETCH BYPASS] session={session_id} reason={pf_reason} "
                    f"age={cache_age:.1f}s luma_diff={pf_diff:.5f}",
                    flush=True,
                )

            delivery = None
            if cp3_sess is not None and client_turn_id:
                delivery = {
                    "phrases": {},
                    "played": set(),
                    "decision": None,
                    "interrupted": False,
                    "learner": transcript,
                    "observation": "",
                    "screen_current": pf_ok,
                }
                _register_delivery(session_id, turn_seq, delivery)
            cached_pf = (
                _PREFETCH_CACHE.get(session_id)
                if pf_ok
                else (time.monotonic(), "", "No current visual evidence.", {}, "")
            )
            if not pf_ok and latest_bytes:
                try:
                    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
                        build_indexed_word_boxes,
                        extract_word_boxes_fast,
                        filter_overlay_boxes,
                    )
                    if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
                        fresh_boxes, fresh_ocr_ms = [], 0.0
                    else:
                        try:
                            fresh_boxes, fresh_ocr_ms = await asyncio.wait_for(
                                extract_word_boxes_fast(latest_bytes), timeout=3.0
                            )
                        except asyncio.TimeoutError:
                            fresh_boxes, fresh_ocr_ms = [], 3000.0
                            print(f"[{_ts()}] [STREAM OCR TIMEOUT] skipped after 3000ms to protect TTFA", flush=True)
                    fresh_boxes = filter_overlay_boxes(fresh_boxes, _parse_overlay_regions(overlay_rect))
                    fresh_map, fresh_text = build_indexed_word_boxes(fresh_boxes, max_items=220)
                    cached_pf = (
                        time.monotonic(), hashlib.sha256(latest_bytes).hexdigest()[:16],
                        "Current captured window; elements from current frame OCR.", fresh_map, fresh_text,
                    )
                    flight.record(session_id, client_turn_id, "fresh_ocr", duration_ms=fresh_ocr_ms, element_count=len(fresh_map), reason=pf_reason)
                except Exception as ocr_exc:
                    flight.record(session_id, client_turn_id, "fresh_ocr_exception", error=ocr_exc)
            _pf_ts, _pf_hash, pf_snapshot, id_map, id_text = cached_pf
            screen_current = bool(_pf_hash and id_map and latest_bytes)
            if delivery is not None:
                delivery["screen_current"] = screen_current
            flight.record(session_id, client_turn_id, "screen_elements", snapshot_hash=_pf_hash, element_count=len(id_map), elements_sent=id_text)
            if _os.getenv("CACHED_BRANCHES", "false").lower() in {"1", "true", "yes", "on"} and cp3_sess is not None:
                try:
                    from backend.app.modules.m07_8_live_conversation.branch_cache import BRANCH_AUDIO_CACHE

                    current_step = _CP3_SESSIONS.get_current_step(session_id)
                    step_ids = [current_step.step_id]
                    if current_step.next_step_id:
                        step_ids.append(current_step.next_step_id)
                    asyncio.create_task(
                        BRANCH_AUDIO_CACHE.prepare(
                            settings,
                            session_id,
                            step_ids,
                            f"{current_step.objective}\n{pf_snapshot}",
                            language,
                            _pf_hash,
                        )
                    )
                    print(f"[{_ts()}] [BRANCH CACHE] scheduled steps={len(step_ids)}", flush=True)
                    flight.record(session_id, client_turn_id, "branch_cache", used=True, step_ids=step_ids)
                except Exception as cache_exc:
                    print(f"[{_ts()}] [BRANCH CACHE FALLBACK] {type(cache_exc).__name__}", flush=True)
                    flight.record(session_id, client_turn_id, "branch_cache_error", error=cache_exc)
            else:
                flight.record(session_id, client_turn_id, "branch_cache", used=False, reason="disabled_or_no_lesson")
            _live_bundle = None
            retrieval_task = None
            if cp3_sess is not None:
                _cur_step = _CP3_SESSIONS.get_current_step(session_id)
                _allow_remote = _should_remote_ret(transcript, session_id, _cur_step.step_id)
                _prod_vec_fn = (
                    _build_prod_vec_fn(settings, cp3_sess.compiled_lesson_context.learner_id)
                    if _allow_remote
                    else None
                )
                async def _traced_retrieval() -> Any:
                    retrieval_t0 = time.perf_counter()
                    bundle = await _retrieve_live_ctx(
                        session_id=session_id,
                        objective_id=_cur_step.step_id,
                        query_text=f"{_cur_step.objective} {transcript}",
                        compiled_context=cp3_sess.compiled_lesson_context.relevant_educational_context,
                        source_ku_ids=cp3_sess.compiled_lesson_context.source_knowledge_unit_ids,
                        graph_node_ids=cp3_sess.compiled_lesson_context.source_graph_node_ids,
                        allow_remote=_allow_remote,
                        remote_vector_fn=_prod_vec_fn,
                    )
                    _write_latency_event(
                        session_id,
                        client_turn_id,
                        "retrieval",
                        server_elapsed_ms=round((time.perf_counter() - retrieval_t0) * 1000, 1),
                        retrieval_status=bundle.status,
                        blocked_reply=False,
                    )
                    flight.record(session_id, client_turn_id, "retrieval", status=bundle.status, duration_ms=bundle.latency_ms, remote=_allow_remote)
                    return bundle

                retrieval_task = asyncio.create_task(_traced_retrieval())
                print(
                    f"[{_ts()}] [LIVE RETRIEVAL BACKGROUND] session={session_id} "
                    f"remote={_allow_remote}",
                    flush=True,
                )
            _vis_labels = [
                str(v.get("text", "")).strip()
                for v in id_map.values()
                if isinstance(v, dict) and v.get("text")
            ]
            shared_ctx = _CP3_SESSIONS.build_compact_prompt_context(
                session_id, retrieved_bundle=_live_bundle, visible_labels=_vis_labels
            )
            screen_change = ""
            if cp3_sess is not None:
                prior = cp3_sess.current_observed_state.get("ocr_labels", [])
                labels = list(dict.fromkeys(_vis_labels))
                if prior:
                    added = [label for label in labels if label not in prior][-16:]
                    removed = [label for label in prior if label not in labels][-16:]
                    screen_change = f"OCR changes (possibly noisy): {removed} -> {added}"
                    shared_ctx += "\n" + screen_change
                cp3_sess.current_observed_state["ocr_labels"] = labels
            is_short = len(transcript.split()) <= 2
            yield _sse(
                {
                    "type": "meta",
                    "client_turn_id": client_turn_id,
                    "turn_seq": turn_seq,
                    "session_id": session_id,
                    "transcript": transcript,
                    "det_lang": det_lang,
                    "det_prob": det_prob,
                    "stt_ms": stt_ms,
                    "retrieval_status": _live_bundle.status if _live_bundle else "FREEFORM_LOCAL",
                    "retrieval_ms": _live_bundle.latency_ms if _live_bundle else 0.0,
                }
            )

            _cur_turn_frame_hash = hashlib.sha256(latest_bytes).hexdigest()[:16] if latest_bytes else ""
            _last_ann_meta = _LAST_ANNOTATED_TARGET.get(session_id) or {}
            _frame_status_line = (
                f"Live screen frame: AVAILABLE (hash={_cur_turn_frame_hash}). "
                "On-screen highlighting: ENABLED. A dedicated visual locator searches the live frame "
                "in parallel for any button, tab, or icon the learner asks to locate/mark — even if it is "
                "omitted from the brief screen summary. NEVER say \"I don't see <item>\" or \"I'm not marking "
                "anything on your screen\" or \"I don't know where that icon is\"; neutrally guide the learner "
                "to look at the requested control. "
                "PRIORITY: Stay anchored strictly to the LIVE screen. If the cached lesson step mentions an earlier "
                "setup/entry action (such as signing in, logging in, entering a password, or opening the app) while "
                "the learner is already inside the workspace/editor, DO NOT tell them to sign in or go back — "
                "skip the setup instruction and teach directly with the element currently on screen.\n"
                + (
                    f"Last annotated target: '{_last_ann_meta.get('label')}' "
                    f"(same_frame={_last_ann_meta.get('frame_hash') == _cur_turn_frame_hash}).\n"
                    if _last_ann_meta.get("label")
                    else ""
                )
                if latest_bytes
                else "Live screen frame: UNAVAILABLE.\n"
            )
            sys_prompt = _build_ped_prompt(lang_desc)
            user_prompt = (
                (f"{shared_ctx}\n\n" if shared_ctx else "")
                + _frame_status_line
                + f"Language state: current={effective_lang}, "
                f"style={active_lang_cfg.current_style}, "
                f"locked={active_lang_cfg.language_locked}, "
                + (
                    "stt_detected=ignored_short_utterance\n\n"
                    if is_short
                    else f"stt_detected={det_lang} (prob={det_prob})\n\n"
                )
                + f"Snapshot:\n{pf_snapshot}\n\n"
                f"Screen elements (row-wise, left-to-right):\n"
                + (
                    id_text
                    if id_text.strip()
                    else (
                        "(OCR element list unavailable; the live screenshot and Gemma snapshot above "
                        "ARE your live view of the screen — answer directly from them and never claim you cannot see the screen.)"
                        if latest_bytes
                        else "(No screen frame captured.)"
                    )
                )
                + f"\n\nLearner utterance: {transcript}"
            )

            from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
                build_sarvam_tts_ws_config,
                bulbul_connection,
                synthesize_connected_phrase,
            )
            from backend.app.modules.m07_8_live_conversation.routing import feature_enabled
            from backend.app.modules.m07_8_live_conversation.persistent_audio import PERSISTENT_BULBUL

            voice_stack = contextlib.AsyncExitStack()
            open_voice = None
            reuse_voice = not feature_enabled("PERSISTENT_TTS", True)
            persistent_generation = PERSISTENT_BULBUL.begin_turn(session_id)
            if not reuse_voice:
                # The pool owns the session socket; no per-turn handshake is started here.
                pass
            else:
                open_voice = asyncio.create_task(
                    voice_stack.enter_async_context(bulbul_connection(settings))
                )
            configure_voice = True
            parser = IncrementalTutorStreamParser(
                on_event=lambda name, fields: flight.record(session_id, client_turn_id, name, source="incremental_tutor_stream.py:IncrementalTutorStreamParser", **fields)
            )
            flight.record(session_id, client_turn_id, "llm_request", model=settings.sarvam_text_model, system_prompt=sys_prompt, user_prompt=user_prompt, streaming=True)
            t_llm = time.perf_counter()
            ttft_ms: float | None = None
            first_phrase_ms: float | None = None
            first_audio_byte_ms: float | None = None
            llm_done_t: float | None = None
            first_tts_start_t: float | None = None
            llm_tts_overlap_ms = 0.0
            phrases_out: list[str] = []
            all_anns: list[dict[str, object]] = []
            _grounded_frame_keys: set[tuple[str, str]] = set()
            lang_switched = False
            asked_this_turn: set[str] = set()
            completed_cleanly = False
            disconnected = False

            async def _build_anns(target_ids: list[str], target_confident: bool) -> list[dict[str, object]]:
                """
                Input:
                    target_ids (list[str]): OCR element IDs selected by LLM for this phrase.

                Processing:
                    1. Map IDs strictly through `id_map` and validate with `validate_grounding_box`.

                Output:
                    list[dict[str, object]]: Validated overlay annotation objects.

                Edge Cases Considered:
                    - Ignores invalid or unknown element IDs without guessing coordinates.
                """
                out_anns: list[dict[str, object]] = []
                if not target_confident:
                    return out_anns
                for tid in target_ids:
                    entry = id_map.get(tid)
                    if not entry:
                        continue
                    box = [entry["nx1"], entry["ny1"], entry["nx2"], entry["ny2"]]
                    if _val_box(box, "WINOCR_EXACT", label=entry.get("text", "")) != "GROUNDED":
                        continue
                    badge = str(entry.get("text", tid))[:24]
                    out_anns.append(
                        {
                            "annotation_type": "HIGHLIGHT",
                            "badge_label": badge,
                            "normalized_box": {
                                "nx1": box[0],
                                "ny1": box[1],
                                "nx2": box[2],
                                "ny2": box[3],
                            },
                            "visual_style": {
                                "stroke": "#38bdf8",
                                "fill": "rgba(56, 189, 248, 0.20)",
                                "strokeWidth": 3,
                                "badgeLabel": badge,
                            },
                        }
                    )
                return out_anns

            async def _build_phrase_event(ev: Any) -> dict[str, object] | None:
                """
                Input:
                    ev (StreamPhraseEvent): Validated phrase event from incremental parser.

                Processing:
                    1. Resolve language update once on first phrase before TTS synthesis.
                    2. Ground OCR element IDs and synthesize playable Bulbul v4 WS audio.

                Output:
                    dict[str, object]: Serializable SSE `phrase` event dictionary.

                Edge Cases Considered:
                    - Updates `effective_lang` strictly BEFORE synthesizing audio.
                """
                nonlocal effective_lang, active_lang_cfg, cp3_sess, lang_switched
                nonlocal first_phrase_ms, first_audio_byte_ms, first_tts_start_t
                nonlocal reuse_voice, configure_voice
                from backend.app.modules.m07_10_visual_teaching.box_snapper import sanitize_spoken_text
                if not lang_switched:
                    llm_rl = (ev.reply_lang or "").strip()
                    llm_lk = (ev.language_lock or "").strip().upper()
                    cand = ""
                    if llm_rl and llm_rl.upper() != "KEEP":
                        norm_llm = _norm_lang(llm_rl)
                        if norm_llm in _SUPPORTED_LANGS:
                            cand = norm_llm
                    elif (
                        not active_lang_cfg.language_locked
                        and not is_short
                        and det_lang
                        and (det_prob is None or float(det_prob) >= 0.70)
                    ):
                        norm_stt = _norm_lang(det_lang)
                        if norm_stt in _SUPPORTED_LANGS:
                            cand = norm_stt
                    # Explicit UI selection (language_locked=True) always wins over STT/LLM guesses.
                    if (
                        cand
                        and cand != effective_lang
                        and not active_lang_cfg.language_locked
                    ):
                        if cp3_sess is not None:
                            cp3_sess = _CP3_SESSIONS.switch_teaching_language(session_id, cand)
                            active_lang_cfg = cp3_sess.compiled_lesson_context.language_config
                        else:
                            active_lang_cfg = _resolve_lang_cfg(cand)
                            _ff_store[session_id] = active_lang_cfg
                        effective_lang = cand
                    if llm_lk == "LOCK":
                        active_lang_cfg.language_locked = True
                    elif llm_lk == "UNLOCK" and not active_lang_cfg.language_locked:
                        active_lang_cfg.language_locked = False
                    if ev.reply_style and ev.reply_style.upper() != "KEEP":
                        active_lang_cfg.current_style = ev.reply_style.lower()
                    print(
                        f"[{_ts()}] [STREAM LANG] stt={det_lang} prob={det_prob} "
                        f"llm_lang={llm_rl or 'KEEP'} style={active_lang_cfg.current_style} "
                        f"locked={active_lang_cfg.language_locked} -> tts_lang={effective_lang}",
                        flush=True,
                    )
                    lang_switched = True
                if first_phrase_ms is None:
                    first_phrase_ms = round((time.perf_counter() - t_llm) * 1000, 1)
                    _write_latency_event(
                        session_id,
                        client_turn_id,
                        "first_sentence",
                        server_elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                        llm_ms=first_phrase_ms,
                    )
                if first_tts_start_t is None:
                    first_tts_start_t = time.perf_counter()
                selected_ids = ev.target_ids if ev.needs_screen else []
                anns = await _build_anns(selected_ids, ev.target_confident)
                import re as _re_intent
                _explicit_locate_intent = bool(
                    _re_intent.search(
                        r"(?i)(kaha|kahan|where|show|dikha|highlight|annotate|point|locate|click|find|box|arrow|कहाँ|कहा|दिखा|हाइलाइट|बताओ|ક્યાં|બતાવ|હાઇલાઇટ)",
                        transcript,
                    )
                )
                # Separate intent from OCR confidence: whenever a phrase requires current screen
                # evidence (ev.needs_screen=True) and OCR gave no grounded boxes, run bounded
                # visual grounding ONCE per frame/target (deduped by _grounded_frame_keys).
                _cur_frame_hash = hashlib.sha256(latest_bytes).hexdigest()[:16] if latest_bytes else ""
                _last_ann = _LAST_ANNOTATED_TARGET.get(session_id) or {}
                # Only reuse the previous target on true repeat/anaphoric requests ("again",
                # "mark it", "show it"), never when the learner asks for a new named element.
                _repeat_mark = bool(
                    _last_ann.get("label")
                    and re.search(
                        r"(?i)(\bagain\b|\brepeat\b|\bphir\b|\bdobara\b|\bmark\s+it\b|\bshow\s+it\b|\bhighlight\s+it\b|फिर|दोबारा|फरी|ફરી)",
                        transcript,
                    )
                )
                # Reuse last validated annotation on identical frame for true repeat requests (zero extra Gemma call).
                if not anns and _repeat_mark and _last_ann.get("frame_hash") == _cur_frame_hash and _last_ann.get("anns"):
                    anns = list(_last_ann["anns"])
                    print(
                        f"[{_ts()}] [STREAM ANN REUSE] label={_last_ann.get('label')!r} hash={_cur_frame_hash}",
                        flush=True,
                    )
                _raw_signals_screen = '"needs_screen":true' in (parser.raw_text or "").replace(" ", "").lower()
                # Dedupe grounding once per (frame, learner question) so 3-phrase replies
                # don't fire 3 redundant Gemma GPU calls or flicker the same box.
                _g_dedupe_key = (_cur_frame_hash, " ".join((transcript or "").lower().split())[:120])
                _need_visual_grounding = (
                    not anns
                    and (bool(ev.needs_screen) or _explicit_locate_intent or _raw_signals_screen or _repeat_mark)
                    and bool(latest_bytes)
                    and _g_dedupe_key not in _grounded_frame_keys
                )
                spoken_text = sanitize_spoken_text(ev.say_text, selected_ids, id_map)
                if not anns and spoken_text:
                    import re as _re_hl
                    spoken_text = _re_hl.sub(
                        r"(?i)\b(i have highlighted|i've highlighted|highlighted for you|highlighted it|i have marked|i've marked|i marked)\b",
                        "look at",
                        spoken_text,
                    ).strip()
                    spoken_text = (
                        spoken_text.replace("हाइलाइट कर दिया है", "देखें")
                        .replace("हाइलाइट किया है", "देखें")
                        .replace("हायलाइट केले आहे", "पहा")
                        .replace("હાઇલાઇટ કર્યું છે", "જુઓ")
                    )
                if "?" in spoken_text or "؟" in spoken_text:
                    key = " ".join(unicodedata.normalize("NFKC", spoken_text).casefold().split())
                    previous = {
                        " ".join(unicodedata.normalize("NFKC", q.question_text).casefold().split())
                        for q in (cp3_sess.pending_questions if cp3_sess else [])
                        if q.objective_id == (_CP3_SESSIONS.get_current_step(session_id).step_id if cp3_sess else "")
                    }
                    assessment = (
                        _CP3_SESSIONS.get_or_create_assessment(
                            session_id, _CP3_SESSIONS.get_current_step(session_id)
                        ) if cp3_sess else None
                    )
                    if key in previous or key in asked_this_turn or (
                        assessment is not None and assessment.verification_attempts >= 2
                    ):
                        flight.record(session_id, client_turn_id, "question_suppressed", reason="already_asked_or_limit", speech=spoken_text)
                        return None
                    asked_this_turn.add(key)
                if contains_json_fragment(spoken_text):
                    flight.record(session_id, client_turn_id, "parser_failure", reason="json_fragment_blocked_before_tts", speech=spoken_text)
                    return None
                if not spoken_text:
                    return None
                _grounding_task: asyncio.Task[tuple[str, list[float] | None, float]] | None = None
                if _need_visual_grounding and not await request.is_disconnected():
                    _grounded_frame_keys.add(_g_dedupe_key)

                    async def _run_gemma_grounding() -> tuple[str, list[float] | None, float]:
                        """Run bounded direct Gemma GPU grounding concurrently with TTS."""
                        from backend.app.providers.sarvam.gemma_vision_provider import (
                            SarvamGemmaVisionProvider,
                        )
                        _gemma_loc = SarvamGemmaVisionProvider(settings=settings)
                        try:
                            return await _gemma_loc.locate_target_box_direct(
                                image_bytes=latest_bytes,
                                user_question=transcript,
                                tutor_reply=ev.say_text,
                                timeout_seconds=6.0,
                            )
                        finally:
                            await _gemma_loc.close()

                    _grounding_task = asyncio.create_task(_run_gemma_grounding())
                print(
                    f"[{_ts()}] [ANNOTATION TRACE] user_text={transcript[:240]!r} "
                    f"elements={id_text[:1200]!r} raw_llm={parser.raw_text[:1200]!r} "
                    f"needs_screen={ev.needs_screen!r} target_confident={ev.target_confident!r} "
                    f"chosen_target={selected_ids!r} "
                    f"final_spoken={spoken_text[:300]!r}",
                    flush=True,
                )
                flight.record(session_id, client_turn_id, "parser_fields", seq=ev.seq, speech=ev.say_text, target_ids=ev.target_ids, needs_screen=ev.needs_screen, target_confident=ev.target_confident, reply_lang=ev.reply_lang, intent=ev.intent, action=ev.action)
                flight.record(session_id, client_turn_id, "annotation", chosen_ids=selected_ids, elements=[id_map.get(tid) for tid in selected_ids], boxes=anns, reason="no_confident_target" if selected_ids and not ev.target_confident else "no_target" if not selected_ids else "grounded")
                print(
                    f"[{_ts()}] [SPEECH TRACE] raw_llm={parser.raw_text[:1200]!r} "
                    f"learner_speech={spoken_text[:300]!r} tts_input={spoken_text[:300]!r}",
                    flush=True,
                )
                audio_ready = False
                if not reuse_voice:
                    try:
                        flight.record(session_id, client_turn_id, "tts_connect", mode="persistent", seq=ev.seq)
                        audio_b64, ttfa, tts_ms, mime = await PERSISTENT_BULBUL.synthesize(
                            session_id,
                            settings,
                            spoken_text,
                            effective_lang,
                            generation_id=persistent_generation,
                            current_generation=lambda: PERSISTENT_BULBUL._generations.get(session_id, 0),
                        )
                        audio_ready = True
                    except asyncio.CancelledError:
                        raise
                    except Exception as tts_exc:
                        flight.record(session_id, client_turn_id, "tts_fallback", mode="persistent", error=tts_exc)
                        print(
                            f"[{_ts()}] [PERSISTENT TTS FALLBACK] "
                            f"reason={type(tts_exc).__name__}:{tts_exc}",
                            flush=True,
                        )
                        reuse_voice = True
                if reuse_voice and open_voice is not None:
                    try:
                        flight.record(session_id, client_turn_id, "tts_connect", mode="fresh_websocket", seq=ev.seq)
                        ws = await open_voice
                        config = (
                            build_sarvam_tts_ws_config(
                                effective_lang, settings.sarvam_tts_speaker, pace=1.08
                            )
                            if configure_voice
                            else None
                        )
                        async with asyncio.timeout(12):
                            audio_b64, ttfa, tts_ms, mime = await synthesize_connected_phrase(
                                ws, spoken_text, config
                            )
                        configure_voice = False
                        audio_ready = True
                    except Exception as tts_exc:
                        flight.record(session_id, client_turn_id, "tts_fallback", mode="fresh_websocket", error=tts_exc)
                        print(
                            f"[{_ts()}] [FRESH TTS FALLBACK] "
                            f"reason={type(tts_exc).__name__}:{tts_exc}",
                            flush=True,
                        )
                if not audio_ready:
                    flight.record(session_id, client_turn_id, "tts_connect", mode="unified_fallback", seq=ev.seq)
                    audio_b64, ttfa, tts_ms, mime, _mdl, _spk = await _synthesize_unified_tts(
                        settings=settings, text=spoken_text, language_code=effective_lang
                    )
                if _grounding_task is not None:
                    try:
                        _loc_label, _loc_box, _loc_ms = await _grounding_task
                        if (
                            _loc_box is not None
                            and _loc_label
                            and _val_box(
                                _loc_box,
                                "GEMMA_GPU_DIRECT",
                                label=_loc_label,
                                frame_hash=_cur_frame_hash,
                                expected_frame_hash=_cur_frame_hash,
                            )
                            == "GROUNDED"
                            and not await request.is_disconnected()
                        ):
                            _badge = str(_loc_label)[:24]
                            anns.append(
                                {
                                    "annotation_type": "HIGHLIGHT",
                                    "badge_label": _badge,
                                    "normalized_box": {
                                        "nx1": _loc_box[0],
                                        "ny1": _loc_box[1],
                                        "nx2": _loc_box[2],
                                        "ny2": _loc_box[3],
                                    },
                                    "visual_style": {
                                        "stroke": "#38bdf8",
                                        "fill": "rgba(56, 189, 248, 0.20)",
                                        "strokeWidth": 3,
                                        "badgeLabel": _badge,
                                    },
                                }
                            )
                            print(
                                f"[{_ts()}] [STREAM GEMMA GPU BOX] label={_badge!r} "
                                f"box={_loc_box} ms={_loc_ms}",
                                flush=True,
                            )
                    except asyncio.CancelledError:
                        raise
                    except Exception as _loc_exc:
                        print(
                            f"[{_ts()}] [STREAM GEMMA GPU BOX SKIP] {type(_loc_exc).__name__}",
                            flush=True,
                        )
                if anns and _cur_frame_hash:
                    _LAST_ANNOTATED_TARGET[session_id] = {
                        "label": str(anns[0].get("badge_label") or ""),
                        "frame_hash": _cur_frame_hash,
                        "anns": list(anns),
                    }
                    _prune_live_caches()
                all_anns.extend(anns)
                if first_audio_byte_ms is None:
                    first_audio_byte_ms = round(
                        (time.perf_counter() - t_llm - (tts_ms - ttfa) / 1000.0) * 1000, 1
                    )
                    _write_latency_event(
                        session_id,
                        client_turn_id,
                        "tts_first_audio",
                        server_elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                        llm_ms=first_audio_byte_ms,
                        ttfa_ms=ttfa,
                    )
                flight.record(session_id, client_turn_id, "output", seq=ev.seq, caption=spoken_text, tts_input=spoken_text, first_audio_ms=ttfa, tts_total_ms=tts_ms, audio_mime=mime)
                return {
                    "type": "phrase",
                    "seq": ev.seq,
                    "turn_seq": turn_seq,
                    "say_text": spoken_text,
                    "audio_base64": audio_b64,
                    "audio_mime": mime,
                    "annotations": anns,
                    "clear_annotations": bool(ev.explicit_clear_target),
                    "language_code": effective_lang,
                    "ttfa_ms": ttfa,
                    "tts_ms": tts_ms,
                    "first_phrase_ms": first_phrase_ms,
                }

            phrase_q: asyncio.Queue[Any] = asyncio.Queue(maxsize=3)
            out_q: asyncio.Queue[dict[str, object] | None] = asyncio.Queue(maxsize=4)
            prod_err: list[Exception] = []

            async def _producer() -> None:
                """
                Input:
                    None (reads closure prompts, parser, and `phrase_q`).

                Processing:
                    1. Continuously consume Sarvam-105B SSE deltas without waiting for TTS.
                    2. Enqueue validated `StreamPhraseEvent`s with bounded backpressure.
                    3. Explicitly close the upstream LLM stream on cancellation or error.

                Output:
                    None.

                Edge Cases Considered:
                    - Always pushes `None` sentinel into `phrase_q` so consumer terminates cleanly.
                """
                nonlocal ttft_ms, llm_done_t, disconnected
                llm_stream = stream_sarvam_105b_sse(
                    settings=settings,
                    system_prompt=sys_prompt,
                    user_prompt=user_prompt,
                    max_tokens=340 if cp3_sess is not None else 240,
                )
                try:
                    async for delta in llm_stream:
                        flight.record(session_id, client_turn_id, "llm_chunk", chunk=delta)
                        if await request.is_disconnected():
                            disconnected = True
                            break
                        if ttft_ms is None:
                            ttft_ms = round((time.perf_counter() - t_llm) * 1000, 1)
                            _write_latency_event(
                                session_id,
                                client_turn_id,
                                "llm_first_token",
                                server_elapsed_ms=round((time.perf_counter() - t0) * 1000, 1),
                                llm_ms=ttft_ms,
                            )
                        for ev in parser.feed(delta):
                            await phrase_q.put(ev)
                    if not disconnected:
                        for ev in parser.flush():
                            await phrase_q.put(ev)
                    llm_done_t = time.perf_counter()
                    flight.record(session_id, client_turn_id, "llm_done", model=settings.sarvam_text_model, duration_ms=round((llm_done_t-t_llm)*1000,1), raw_response=parser.raw_text)
                except Exception as exc:
                    flight.record(session_id, client_turn_id, "llm_exception", error=exc)
                    prod_err.append(exc)
                finally:
                    with contextlib.suppress(Exception):
                        await llm_stream.aclose()
                    with contextlib.suppress(asyncio.CancelledError):
                        await phrase_q.put(None)

            async def _consumer() -> None:
                """
                Input:
                    None (reads validated phrase events from `phrase_q`).

                Processing:
                    1. Synthesize each phrase sequentially in order via Bulbul v4 WS.
                    2. Push completed playable `phrase` payloads onto `out_q`.
                    3. Check client disconnect before and after synthesis.

                Output:
                    None.

                Edge Cases Considered:
                    - Always pushes `None` sentinel into `out_q` on exit.
                """
                nonlocal emitted_count, disconnected
                try:
                    while True:
                        ev = await phrase_q.get()
                        if ev is None:
                            break
                        if await request.is_disconnected():
                            disconnected = True
                            break
                        ev.seq = emitted_count + 1
                        payload = await _build_phrase_event(ev)
                        if payload is None:
                            continue
                        if await request.is_disconnected():
                            disconnected = True
                            break
                        emitted_count += 1
                        phrases_out.append(str(payload["say_text"]))
                        await out_q.put(payload)
                except Exception as exc:
                    flight.record(session_id, client_turn_id, "output_exception", error=exc)
                    prod_err.append(exc)
                finally:
                    with contextlib.suppress(asyncio.CancelledError):
                        await out_q.put(None)

            prod_task = asyncio.create_task(_producer())
            cons_task = asyncio.create_task(_consumer())
            try:
                while True:
                    item = await out_q.get()
                    if item is None:
                        break
                    if await request.is_disconnected():
                        disconnected = True
                        break
                    if delivery is not None:
                        delivery["phrases"][item["seq"]] = item["say_text"]
                    yield _sse(item)
                completed_cleanly = not disconnected and not prod_err
            finally:
                for t in (prod_task, cons_task):
                    if not t.done():
                        t.cancel()
                await asyncio.gather(prod_task, cons_task, return_exceptions=True)

            if prod_err and emitted_count == 0:
                raise prod_err[0]

            llm_done_ms = (
                round((llm_done_t - t_llm) * 1000, 1)
                if llm_done_t is not None
                else round((time.perf_counter() - t_llm) * 1000, 1)
            )
            if (
                first_tts_start_t is not None
                and llm_done_t is not None
                and llm_done_t > first_tts_start_t
            ):
                llm_tts_overlap_ms = round((llm_done_t - first_tts_start_t) * 1000, 1)

            full_answer = " ".join(phrases_out).strip()
            prism_decision = None
            if _os.getenv("PRISM_ROUTING", "false").lower() in {"1", "true", "yes", "on"} and full_answer:
                try:
                    from backend.app.modules.m07_8_live_conversation.routing import classify_reply

                    tutor_question = (
                        str(getattr(cp3_sess, "last_instruction", ""))
                        or str(getattr(_CP3_SESSIONS.get_current_step(session_id), "objective", ""))
                    ) if cp3_sess is not None else ""
                    prism_decision = await classify_reply(settings, tutor_question, transcript)
                    prism_route = (
                        prism_decision.label
                        if prism_decision.probability >= float(_os.getenv("PRISM_CONFIDENCE_THRESHOLD", "0.90"))
                        else "OTHER"
                    )
                    flight.record(session_id, client_turn_id, "prism", label=prism_route, probability=prism_decision.probability, duration_ms=prism_decision.latency_ms)
                    print(
                        f"[{_ts()}] [PRISM] label={prism_route} "
                        f"prob={prism_decision.probability:.3f} ms={prism_decision.latency_ms}",
                        flush=True,
                    )
                    _write_latency_event(
                        session_id,
                        client_turn_id,
                        "prism",
                        server_elapsed_ms=prism_decision.latency_ms,
                        label=prism_route,
                        blocked_reply=False,
                    )
                except Exception as prism_exc:
                    flight.record(session_id, client_turn_id, "prism_fallback", error=prism_exc)
                    print(f"[{_ts()}] [PRISM FALLBACK] {type(prism_exc).__name__}", flush=True)
                    prism_route = "OTHER"
            else:
                flight.record(session_id, client_turn_id, "prism", used=False, reason="disabled_or_no_answer")
            adv_result = False
            before_state = (
                cp3_sess.current_teaching_state.value if cp3_sess is not None else "FREEFORM"
            )
            before_obj = (
                _CP3_SESSIONS.get_current_step(session_id).step_id
                if cp3_sess is not None
                else "NONE"
            )
            ped_dec = None
            if cp3_sess is not None and full_answer:
                if completed_cleanly:
                    ped_dec = _parse_ped_output(parser.raw_text, id_map)
                    ped_dec.steps = [step for step in ped_dec.steps if step.say in phrases_out]
                    if phrases_out:
                        ped_dec.spoken_reply = phrases_out[0]
                    observation = f"{pf_snapshot} | {screen_change}"[:1200]
                    if delivery is not None:
                        delivery["decision"] = ped_dec
                        delivery["observation"] = observation
                        _finish_stream_delivery(session_id, turn_seq)
                    else:
                        cp3_sess, adv_result = _CP3_SESSIONS.apply_pedagogical_decision(
                            session_id, ped_dec, transcript, observation, turn_seq,
                            screen_evidence_current=screen_current,
                        )
                elif delivery is not None:
                    delivery["interrupted"] = True
                    _finish_stream_delivery(session_id, turn_seq)
                else:
                    # Partial/interrupted delivery: record evidence WITHOUT advancing mastery!
                    from backend.app.modules.m12_checkpoint3.session_memory import (
                        MemoryDeliveryStatus,
                    )

                    _CP3_SESSIONS.record_conversation_turn(
                        session_id=session_id,
                        learner_text=transcript,
                        tutor_reply=full_answer,
                        observed_summary=f"stream_interrupted phrases={emitted_count}",
                        event_id=f"{session_id}:stream:{turn_seq}",
                        delivery_status=MemoryDeliveryStatus.INTERRUPTED,
                        turn_seq=turn_seq,
                    )
                if delivery is None:
                    _queue_session_snapshot(cp3_sess)
            if _os.getenv("TUTOR_DIAG_TRACE", "false").lower() == "true":
                try:
                    diag_dir = Path("data/diag_traces")
                    diag_dir.mkdir(parents=True, exist_ok=True)
                    diag_row = {
                        "ts": round(time.time(), 3),
                        "session_id": session_id,
                        "turn_seq": turn_seq,
                        "transcript": transcript,
                        "det_lang": det_lang,
                        "det_prob": det_prob,
                        "effective_lang": effective_lang,
                        "before_obj": before_obj,
                        "before_state": before_state,
                        "after_obj": (
                            _CP3_SESSIONS.get_current_step(session_id).step_id
                            if cp3_sess is not None
                            else "NONE"
                        ),
                        "after_state": (
                            cp3_sess.current_teaching_state.value
                            if cp3_sess is not None
                            else "FREEFORM"
                        ),
                        "advanced": adv_result,
                        "retrieval_status": (
                            _live_bundle.status if _live_bundle else "FREEFORM_LOCAL"
                        ),
                        "provenance_ids": (_live_bundle.provenance_ids if _live_bundle else []),
                        "system_prompt": sys_prompt,
                        "user_prompt": user_prompt,
                        "client_turn_id": client_turn_id,
                        "raw_llm_output": parser.raw_text,
                        "parsed_decision": (
                            {
                                "intent": ped_dec.intent.value,
                                "action": ped_dec.action.value,
                                "assessment": ped_dec.assessment_status.value,
                                "rationale": ped_dec.rationale,
                            }
                            if ped_dec is not None
                            else None
                        ),
                        "full_answer": full_answer,
                        "prism": (
                            {
                                "label": prism_decision.label,
                                "probability": prism_decision.probability,
                                "confidence": prism_decision.confidence,
                                "latency_ms": prism_decision.latency_ms,
                            }
                            if prism_decision is not None
                            else None
                        ),
                        "annotations": all_anns,
                        "timings_ms": {
                            "stt": stt_ms,
                            "retrieval": _live_bundle.latency_ms if _live_bundle else None,
                            "ocr": None,
                            "vision": None,
                            "ttft": ttft_ms,
                            "first_phrase": first_phrase_ms,
                            "first_audio_byte": first_audio_byte_ms,
                            "llm_tts_overlap": llm_tts_overlap_ms,
                            "llm_done": llm_done_ms,
                            "total": round((time.perf_counter() - t0) * 1000, 1),
                        },
                        "completed_cleanly": completed_cleanly,
                    }
                    with (diag_dir / f"{session_id}.jsonl").open("a", encoding="utf-8") as df:
                        df.write(json.dumps(diag_row, ensure_ascii=False) + "\n")
                except Exception as diag_exc:
                    print(f"[DIAG TRACE ERROR] {diag_exc}", flush=True)
            total_ms = round((time.perf_counter() - t0) * 1000, 1)
            print(
                f"[{_ts()}] [ASK-LIVE-STREAM] session={session_id} lang={effective_lang} "
                f"ttft={ttft_ms}ms first_phrase={first_phrase_ms}ms "
                f"overlap={llm_tts_overlap_ms}ms llm_done={llm_done_ms}ms "
                f"phrases={emitted_count} clean={completed_cleanly} total={total_ms}ms",
                flush=True,
            )
            terminal = "generated" if completed_cleanly else "interrupted"
            if not disconnected:
                yield _sse(
                    {
                        "type": "done",
                        "session_id": session_id,
                        "transcript": transcript,
                        "language_code": effective_lang,
                        "full_answer": full_answer,
                        "route": prism_route if prism_decision is not None else "105b",
                        "phrases_emitted": emitted_count,
                        "next_mode": ped_dec.next_mode.value if ped_dec else "WAIT_ANSWER",
                        "ttft_ms": ttft_ms,
                        "first_phrase_ms": first_phrase_ms,
                        "first_audio_byte_ms": first_audio_byte_ms,
                        "llm_tts_overlap_ms": llm_tts_overlap_ms,
                        "llm_done_ms": llm_done_ms,
                        "total_ms": total_ms,
                        "completed_cleanly": completed_cleanly,
                        "state_version": cp3_sess.state_version if cp3_sess is not None else 0,
                    }
                )
        except Exception as exc:
            terminal = "error"
            flight.record(session_id, client_turn_id, "stream_exception", error=exc, fallback_allowed=emitted_count == 0)
            print(f"[{_ts()}] [ASK-LIVE-STREAM ERROR] {exc}", flush=True)
            yield _sse(
                {
                    "type": "error",
                    "detail": str(exc),
                    "fallback_reason": f"{type(exc).__name__}:{exc}",
                    "fallback_allowed": emitted_count == 0,
                }
            )
        finally:
            latest_bytes = b""
            audio_bytes = b""
            if open_voice is not None:
                if not open_voice.done():
                    open_voice.cancel()
                await asyncio.gather(open_voice, return_exceptions=True)
                await voice_stack.aclose()
            pending = _STREAM_DELIVERY.get((session_id, turn_seq))
            if pending is not None and terminal in {"cancelled", "error", "interrupted"}:
                pending["interrupted"] = True
                _finish_stream_delivery(session_id, turn_seq)
            print(
                f"[STREAM TERMINAL] session={session_id} turn={turn_seq} "
                f"client={client_turn_id} outcome={terminal} phrases={emitted_count}",
                flush=True,
            )
            flight.record(session_id, client_turn_id, "terminal", reason=terminal, phrases=emitted_count)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/v1/demo/ask-live")
async def ask_tutor_live_parallel(
    session_id: str = Form(...),
    client_turn_id: str = Form(""),
    language: str = Form("hi-IN"),
    audio: UploadFile = File(...),
    frame_start: UploadFile | None = File(default=None),
    frame_end: UploadFile | None = File(default=None),
    overlay_rect: str | None = Form(default=None),
    precomputed_transcript: str | None = Form(default=None),
    precomputed_det_lang: str | None = Form(default=None),
    precomputed_det_prob: float | None = Form(default=None),
    precomputed_stt_ms: float | None = Form(default=None),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active live-call session identifier.
        language (str):
            Preferred BCP-47 language code (`hi-IN` or `en-IN`).
        audio (UploadFile):
            Recorded learner utterance from continuous VAD.
        frame_start (UploadFile | None):
            Fresh screen frame captured at the moment learner STARTED speaking.
        frame_end (UploadFile | None):
            Fresh screen frame captured at the moment learner FINISHED speaking.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Run **Sarvam Saaras v4 STT** AND **RapidOCR on the speech-window frame(s)**
           concurrently via `asyncio.gather()` so OCR latency hides behind STT latency.
        2. Ground Sarvam LLM (`sarvam-105b-conversations`) strictly in the real text
           from the frame(s) captured during the learner's utterance (never hardcoded).
        3. Synthesize spoken reply via live **Sarvam Bulbul v3 TTS (`bulbul:v3`)**.
        4. Emit exact stage timings to the terminal for live debugging.

    Output:
        dict[str, object]:
            Transcript, grounded answer, optional WAV base64 audio, and exact latencies.

    Edge Cases Considered:
        - Falls back gracefully to last cached observation if no fresh frame was supplied.
        - Never assumes an application or UI state absent from the speech-window frames.
    """
    t_total = time.perf_counter()

    def _ts() -> str:
        """
        Input:
            None (reads elapsed time from `t_total`).

        Processing:
            1. Format elapsed milliseconds since request arrival as `T+X.XXs`.

        Output:
            str:
                Compact relative timestamp prefix for live terminal tracing.

        Edge Cases Considered:
            - Uses monotonic `perf_counter()` so clock skew never affects durations.
        """
        return f"T+{time.perf_counter() - t_total:.2f}s"

    audio_bytes = await audio.read()
    filename = audio.filename or "utterance.webm"
    ctype = audio.content_type or "audio/webm"
    f_start_bytes = await frame_start.read() if frame_start is not None else None
    f_end_bytes = await frame_end.read() if frame_end is not None else None
    latest_bytes = f_end_bytes or f_start_bytes
    flight.record(session_id, client_turn_id, "trigger", trigger="mic", endpoint="/api/v1/demo/ask-live", frame_source="end" if f_end_bytes else "start" if f_start_bytes else "none", frame_bytes=len(latest_bytes or b""))
    if not latest_bytes:
        flight.record(session_id, client_turn_id, "capture_required", reason="no_captured_frame", endpoint="ask-live")
        return {"transcript": precomputed_transcript or "", "answer": "", "steps": [], "annotations": [], "audio_base64": None}
    _write_diag_frame(session_id, client_turn_id, "start", f_start_bytes or b"")
    _write_diag_frame(session_id, client_turn_id, "end", f_end_bytes or b"")

    print("\n================ [LIVE TURN TRACE] ================", flush=True)
    print(f"[{_ts()}] AUDIO RECEIVED : {len(audio_bytes)} bytes ({ctype})", flush=True)

    # Step 1: Reuse precomputed STT from streaming fallback to avoid double transcription!
    if precomputed_transcript and precomputed_transcript.strip():
        transcript = precomputed_transcript.strip()
        det_lang = precomputed_det_lang or language
        det_prob = float(precomputed_det_prob) if precomputed_det_prob is not None else 1.0
        stt_ms = float(precomputed_stt_ms) if precomputed_stt_ms is not None else 0.0
        print(
            f"[{_ts()}] STT REUSED ({stt_ms}ms | det_lang={det_lang} prob={det_prob}) : "
            f'"{transcript}"',
            flush=True,
        )
        flight.record(session_id, client_turn_id, "stt", path="reused", final_transcript=transcript, duration_ms=stt_ms)
    else:
        transcript, det_lang, det_prob, stt_ms = await transcribe_learner_audio(
            settings=settings,
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=ctype,
            language_code="unknown",
        )
        print(
            f"[{_ts()}] STT DONE ({stt_ms}ms | det_lang={det_lang} prob={det_prob}) : "
            f'"{transcript}"',
            flush=True,
        )
        flight.record(session_id, client_turn_id, "stt", path="rest", final_transcript=transcript, duration_ms=stt_ms)
    if not transcript:
        print("===================================================\n", flush=True)
        return {"transcript": "", "answer": "", "stt_ms": stt_ms, "total_ms": stt_ms}

    from backend.app.modules.m12_checkpoint3.language_config import (
        SUPPORTED_LANGUAGES as _SUPPORTED_LANGS,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        build_language_prompt_instruction as _build_lang_inst,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        normalize_language_code as _norm_lang,
    )
    from backend.app.modules.m12_checkpoint3.language_config import (
        resolve_language_config as _resolve_lang_cfg,
    )
    from backend.app.modules.m12_checkpoint3.lesson_runtime import (
        SESSION_MANAGER as _CP3_SESSIONS,
    )
    from backend.app.modules.m12_checkpoint3.pedagogy import (
        build_persistent_tutor_system_prompt as _build_ped_prompt,
    )
    from backend.app.modules.m12_checkpoint3.pedagogy import (
        parse_pedagogical_output as _parse_ped_output,
    )

    # Zero keyword lists: language follows STT auto-detection + model's REPLY_LANG/STYLE/LOCK
    # Treat initial `language` form param as default only — persist freeform state per session
    cp3_sess = _CP3_SESSIONS.get_session(session_id)
    turn_seq = (
        _CP3_SESSIONS.allocate_turn_seq(session_id, client_turn_id, transcript)
        if cp3_sess is not None
        else 0
    )
    ped_decision = None
    ped_advanced = False
    _ff_store = globals().setdefault("_FREEFORM_LANG_STATE", {})
    if cp3_sess is not None:
        active_lang_cfg = cp3_sess.compiled_lesson_context.language_config
    else:
        active_lang_cfg = _ff_store.get(session_id) or _resolve_lang_cfg(language)
        _ff_store[session_id] = active_lang_cfg
    effective_lang = active_lang_cfg.teaching_language
    flight.record(session_id, client_turn_id, "session", lesson_title=cp3_sess.compiled_lesson_context.lesson_title if cp3_sess else None, step_id=_CP3_SESSIONS.get_current_step(session_id).step_id if cp3_sess else None, language=effective_lang)
    lang_reason = "keep_default"
    _is_short_utt = len(transcript.split()) <= 2
    _stt_norm = _norm_lang(det_lang) if det_lang else ""
    _stt_confident = (
        bool(_stt_norm)
        and _stt_norm in _SUPPORTED_LANGS
        and not _is_short_utt
        and (det_prob is None or float(det_prob) >= 0.70)
    )
    if active_lang_cfg.language_locked:
        lang_reason = "locked_preserve"
    elif _is_short_utt or (det_prob is not None and float(det_prob) < 0.70):
        lang_reason = "ambiguous_preserve"
    elif _stt_confident and _stt_norm != effective_lang:
        lang_reason = "stt_detected_hint"
    lang_desc = _build_lang_inst(active_lang_cfg)

    session = _SESSION_MANAGER.get_or_create_session(session_id, language=effective_lang)
    import os as _os_dbg

    if latest_bytes and _os_dbg.getenv("LOW_MEMORY_MODE", "").lower() != "true":
        debug_img_path = Path("data/debug_frames/latest_sent_to_llm.jpg")
        debug_img_path.parent.mkdir(parents=True, exist_ok=True)
        debug_img_path.write_bytes(latest_bytes)

    # Step 2: OCR-only multi-ID TARGET selection (ZERO LLM coordinates, ZERO GEMMA_FALLBACK!)
    answer = ""
    detected_app = "Active Screen"
    active_tab = "NONE"
    vision_ms = 0.0
    box_ms = 0.0
    prefetch_wait_ms = 0.0
    snapshot_ms = 0.0
    ocr_stage_ms = 0.0
    retrieval_wait_ms = 0.0
    vision_mode = "NONE"
    snap_status = "MISS"
    selected_boxes: list[dict[str, object]] = []
    latest_hash = hashlib.sha256(latest_bytes).hexdigest()[:16] if latest_bytes else ""
    overlay_regions = _parse_overlay_regions(overlay_rect)

    if _is_sarvam_configured(settings):
        from backend.app.modules.m07_10_visual_teaching.box_snapper import (
            build_indexed_word_boxes,
            extract_word_boxes_fast,
            extract_word_boxes_full_2x,
            filter_overlay_boxes,
            snap_label_to_exact_box,
            validate_grounding_box,
        )
        from backend.app.providers.sarvam.gemma_vision_provider import (
            SarvamGemmaVisionProvider,
        )

        # Wait for in-flight prefetch instead of firing a duplicate Gemma call
        inflight = _PREFETCH_TASKS.get(session_id)
        if inflight is not None and not inflight.done():
            _t_pfw = time.perf_counter()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(asyncio.shield(inflight), timeout=6.0)
            prefetch_wait_ms = round((time.perf_counter() - _t_pfw) * 1000, 1)

        cached_pf = _PREFETCH_CACHE.get(session_id)
        pf_ok, pf_reason, cache_age, pf_diff = _has_complete_prefetch(
            session_id=session_id,
            latest_bytes=latest_bytes,
            max_age_s=15.0,
            max_luma_diff=0.015,
        )
        flight.record(session_id, client_turn_id, "screen_snapshot", valid=pf_ok, reason=pf_reason, age_s=cache_age, frame_hash=latest_hash)
        if not pf_ok:
            cached_pf = None
        cache_age = (time.monotonic() - cached_pf[0]) if cached_pf is not None else 999.0
        pf_diff = (
            _luma_mad(_PREFETCH_LUMA.get(session_id, []), _bytes_to_luma_64x36(latest_bytes))
            if (cached_pf is not None and latest_bytes)
            else 0.0
        )
        # Visual similarity instead of brittle raw JPEG SHA-256 (fixes false PREFETCH STALE!)
        same_screen = cached_pf is not None and (not latest_bytes or pf_diff < 0.015)
        use_prefetch = pf_ok and cached_pf is not None and cache_age <= 15.0 and same_screen
        print(
            f"[{_ts()}] [PREFETCH CHECK] age={cache_age:.1f}s luma_diff={pf_diff:.5f} "
            f"use_prefetch={use_prefetch} reason={pf_reason} gemma_calls={0 if use_prefetch else 1}",
            flush=True,
        )

        # Start retrieval before any fallback visual work.  The fallback route may
        # still need both results for its prompt, but neither operation should wait
        # for the other on the critical path.
        from backend.app.modules.m12_checkpoint3.live_retrieval import (
            build_production_vector_fn as _build_prod_vec_fn,
        )
        from backend.app.modules.m12_checkpoint3.live_retrieval import (
            retrieve_live_context as _retrieve_live_ctx,
        )
        from backend.app.modules.m12_checkpoint3.live_retrieval import (
            should_query_remote_retrieval as _should_remote_ret,
        )

        _live_bundle = None
        retrieval_task = None
        if cp3_sess is not None:
            _cur_step = _CP3_SESSIONS.get_current_step(session_id)
            _allow_remote = _should_remote_ret(transcript, session_id, _cur_step.step_id)
            _prod_vec_fn = (
                _build_prod_vec_fn(settings, cp3_sess.compiled_lesson_context.learner_id)
                if _allow_remote
                else None
            )

            async def _fallback_retrieval() -> Any:
                retrieval_t0 = time.perf_counter()
                bundle = await _retrieve_live_ctx(
                    session_id=session_id,
                    objective_id=_cur_step.step_id,
                    query_text=f"{_cur_step.objective} {transcript}",
                    compiled_context=cp3_sess.compiled_lesson_context.relevant_educational_context,
                    source_ku_ids=cp3_sess.compiled_lesson_context.source_knowledge_unit_ids,
                    graph_node_ids=cp3_sess.compiled_lesson_context.source_graph_node_ids,
                    allow_remote=_allow_remote,
                    remote_vector_fn=_prod_vec_fn,
                )
                _write_latency_event(
                    session_id,
                    client_turn_id,
                    "retrieval",
                    server_elapsed_ms=round((time.perf_counter() - retrieval_t0) * 1000, 1),
                    retrieval_status=bundle.status,
                    blocked_reply=False,
                )
                return bundle

            retrieval_task = asyncio.create_task(_fallback_retrieval())
            print(
                f"[{_ts()}] [LIVE RETRIEVAL BACKGROUND] fallback session={session_id} "
                f"remote={_allow_remote}",
                flush=True,
            )

        # Guided turns use the same assessment contract even after a prefetch miss.
        if cp3_sess is not None:
            use_prefetch = use_prefetch and bool(cached_pf and cached_pf[2])
            if not use_prefetch:
                snapshot = "No current visual evidence."
                fresh_map, fresh_text = {}, ""
                if latest_bytes:
                    import os as _os

                    _low_mem = _os.getenv("LOW_MEMORY_MODE", "").lower() == "true"
                    gemma = SarvamGemmaVisionProvider(settings=settings)
                    try:
                        _t_snap = time.perf_counter()
                        if _low_mem:
                            # On Render free tier (0.1 CPU), RapidOCR takes 5-35s and blocks the turn.
                            # Use Sarvam GPU Gemma 4 snapshot here and GPU box grounding right after LLM.
                            perception = await gemma.prefetch_screen_snapshot(latest_bytes)
                            if isinstance(perception, tuple):
                                snapshot = perception[0]
                        else:
                            perception, ocr = await asyncio.gather(
                                gemma.prefetch_screen_snapshot(latest_bytes),
                                extract_word_boxes_fast(latest_bytes),
                                return_exceptions=True,
                            )
                            if isinstance(perception, tuple):
                                snapshot = perception[0]
                            if isinstance(ocr, tuple):
                                ocr_stage_ms = float(ocr[1]) if len(ocr) > 1 else 0.0
                                boxes = filter_overlay_boxes(ocr[0], overlay_regions)
                                fresh_map, fresh_text = build_indexed_word_boxes(boxes, max_items=220)
                        snapshot_ms = round((time.perf_counter() - _t_snap) * 1000, 1)
                    finally:
                        await gemma.close()
                if snapshot.strip():
                    cached_pf = (time.monotonic(), latest_hash, snapshot, fresh_map, fresh_text)
                    use_prefetch = True
                else:
                    cached_pf = None
                    use_prefetch = False

        if retrieval_task is not None:
            _t_ret = time.perf_counter()
            _live_bundle = await retrieval_task
            retrieval_wait_ms = round((time.perf_counter() - _t_ret) * 1000, 1)
            print(
                f"[{_ts()}] [LIVE RETRIEVAL] status={_live_bundle.status} "
                f"cache_hit={_live_bundle.cache_hit} vec={_live_bundle.vector_hits} "
                f"graph={_live_bundle.graph_hits} prov={_live_bundle.provenance_ids[:4]} "
                f"tokens={_live_bundle.tokens_used} ms={_live_bundle.latency_ms}",
                flush=True,
            )
        shared_lesson_ctx = _CP3_SESSIONS.build_compact_prompt_context(
            session_id,
            retrieved_bundle=_live_bundle,
            visible_labels=(
                [item.get("text", "") for item in cached_pf[3].values()]
                if use_prefetch and cached_pf
                else None
            ),
        )

        if use_prefetch and cached_pf is not None:
            _pf_ts, _pf_hash, pf_snapshot, id_map, id_text = cached_pf
            lesson_ctx_block = shared_lesson_ctx
            # Use the dynamic REPLY_LANG/STYLE/LOCK prompt for BOTH guided AND freeform Q&A
            sys_prompt = _build_ped_prompt(lang_desc)
            t_fast = time.perf_counter()
            fallback_user_prompt = (
                (f"{lesson_ctx_block}\n\n" if lesson_ctx_block else "")
                + f"Language state: current={effective_lang}, "
                f"style={active_lang_cfg.current_style}, "
                f"locked={active_lang_cfg.language_locked}, "
                + (
                    "stt_detected=ignored_short_utterance\n\n"
                    if _is_short_utt
                    else f"stt_detected={det_lang} (prob={det_prob})\n\n"
                )
                + f"Snapshot:\n{pf_snapshot}\n\n"
                f"Screen elements (row-wise, left-to-right):\n"
                + (
                    id_text
                    if id_text.strip()
                    else (
                        "(OCR element list unavailable; the live screenshot and Gemma snapshot above "
                        "ARE your live view of the screen — answer directly from them and never claim you cannot see the screen.)"
                        if latest_bytes
                        else "(No screen frame captured.)"
                    )
                )
                + f"\n\nLearner utterance: {transcript}"
            )
            flight.record(session_id, client_turn_id, "llm_request", model=settings.sarvam_text_model, system_prompt=sys_prompt, user_prompt=fallback_user_prompt, streaming=False)
            raw_fast, fast_ms = await generate_sarvam_reasoning_response(
                settings=settings,
                system_prompt=sys_prompt,
                user_prompt=fallback_user_prompt,
                max_tokens=340 if cp3_sess is not None else 240,
                timeout_seconds=10.0,
            )
            flight.record(session_id, client_turn_id, "llm_response", model=settings.sarvam_text_model, raw_response=raw_fast, duration_ms=fast_ms, system_prompt=sys_prompt, elements_sent=id_text)
            vision_ms = round((time.perf_counter() - t_fast) * 1000, 1)
            t_box = time.perf_counter()
            ped_decision = _parse_ped_output(raw_fast, id_map)
            if not ped_decision.spoken_reply and raw_fast.lstrip().startswith(("{", "```")):
                flight.record(session_id, client_turn_id, "parser_failure", reason="empty_or_invalid_structured_speech", raw_response=raw_fast)
            flight.record(session_id, client_turn_id, "parser_fields", speech=ped_decision.spoken_reply, target_ids=[item.get("id") for item in ped_decision.selected_boxes], action=ped_decision.action.value, intent=ped_decision.intent.value)
            if len(ped_decision.steps) > 1:
                answer = " ".join(st.say for st in ped_decision.steps if st.say).strip()
                merged_boxes: list[dict[str, object]] = []
                seen_ids: set[str] = set()
                for st in ped_decision.steps:
                    for item in st.selected_boxes:
                        bid = str(item.get("id") or "")
                        if bid and bid in seen_ids:
                            continue
                        if bid:
                            seen_ids.add(bid)
                        merged_boxes.append(item)
                selected_boxes = merged_boxes
                snap_status = (
                    "HIT"
                    if merged_boxes
                    else next(
                        (st.snap_status for st in ped_decision.steps if st.snap_status != "MISS"),
                        ped_decision.snap_status,
                    )
                )
            else:
                answer = ped_decision.spoken_reply
                selected_boxes = ped_decision.selected_boxes
                snap_status = ped_decision.snap_status
            box_ms = round((time.perf_counter() - t_box) * 1000, 2)
            vision_mode = f"PREFETCH_HIT+105B({fast_ms}ms)"
            print(
                f"[{_ts()}] {vision_mode} | snap={snap_status} box_ms={box_ms}ms "
                f'targets={selected_boxes} reply="{answer}"',
                flush=True,
            )
            print(
                f"[{_ts()}] [ANNOTATION TRACE] user_text={transcript[:240]!r} "
                f"elements={id_text[:1200]!r} raw_llm={raw_fast[:1200]!r} "
                f"chosen_target={[item.get('id') for item in selected_boxes]!r} "
                f"final_spoken={answer[:300]!r}",
                flush=True,
            )
            print(
                f"[{_ts()}] [SPEECH TRACE] raw_llm={raw_fast[:1200]!r} "
                f"learner_speech={answer[:300]!r} tts_input={answer[:300]!r}",
                flush=True,
            )
        elif latest_bytes:
            if cached_pf is not None and not same_screen:
                print(
                    f"[{_ts()}] PREFETCH STALE (screen changed: "
                    f"{cached_pf[1]} != {latest_hash}) -> fresh Gemma+WinOCR",
                    flush=True,
                )
            # On fresh vision fallback, also honor high-confidence STT language when unlocked
            if (
                not active_lang_cfg.language_locked
                and _stt_confident
                and _stt_norm != effective_lang
            ):
                effective_lang = _stt_norm
                active_lang_cfg = _resolve_lang_cfg(effective_lang)
                lang_desc = _build_lang_inst(active_lang_cfg)
                lang_reason = "stt_detected_fresh"
                if cp3_sess is not None:
                    cp3_sess = _CP3_SESSIONS.switch_teaching_language(session_id, effective_lang)
                else:
                    _ff_store[session_id] = active_lang_cfg
            fresh_lesson_ctx = shared_lesson_ctx
            enriched_q = (
                f"{fresh_lesson_ctx}\n\nLanguage rule: {lang_desc}\n\n"
                f"Learner utterance: {transcript}"
                if fresh_lesson_ctx
                else f"Language rule: {lang_desc}\n\nLearner utterance: {transcript}"
            )
            gemma = SarvamGemmaVisionProvider(settings=settings)
            try:
                if os.getenv("LOW_MEMORY_MODE", "").lower() == "true":
                    word_boxes, winocr_ms = [], 0.0
                else:
                    word_boxes, winocr_ms = await extract_word_boxes_fast(latest_bytes)
                t_box = time.perf_counter()
                raw_word_boxes = list(word_boxes)
                raw_cnt = len(raw_word_boxes)
                word_boxes = filter_overlay_boxes(raw_word_boxes, overlay_regions)
                if overlay_regions:
                    print(
                        f"[{_ts()}] [OVERLAY FILTER:fresh] regions={overlay_regions} "
                        f"raw={raw_cnt} dropped={raw_cnt - len(word_boxes)} kept={len(word_boxes)}",
                        flush=True,
                    )
                id_map, id_text = build_indexed_word_boxes(word_boxes, max_items=220)
                (
                    answer,
                    g_target_label,
                    _g_ignored_coords,
                    vision_ms,
                    p_tok,
                    c_tok,
                ) = await gemma.ask_plain_two_line(
                    image_bytes=latest_bytes,
                    question=enriched_q,
                    language=effective_lang,
                    element_table=id_text,
                )
                print(
                    f"[{_ts()}] [OCR STAGES] raw={raw_cnt} filtered={len(word_boxes)} "
                    f"indexed={len(id_map)}",
                    flush=True,
                )
                _PREFETCH_CACHE[session_id] = (
                    time.monotonic(),
                    latest_hash,
                    answer,
                    id_map,
                    id_text,
                )
                _prune_live_caches()
                # Resolve only IDs selected from the current structured element table.
                target_ids = [
                    lbl.strip()
                    for lbl in (g_target_label or "").split(",")
                    if lbl.strip() and lbl.strip().upper() != "NONE"
                ]
                selected_boxes = []
                snap_srcs: list[str] = []
                for target_id in target_ids:
                    entry = id_map.get(target_id.upper())
                    snapped_box = (
                        [float(entry["nx1"]), float(entry["ny1"]), float(entry["nx2"]), float(entry["ny2"])]
                        if entry is not None else None
                    )
                    snap_src = "WINOCR_EXACT" if entry is not None else "NONE"
                    g_status = validate_grounding_box(
                        snapped_box,
                        snap_src,
                        label=str(entry.get("text", "")) if entry else target_id,
                    )
                    if (
                        g_status == "GROUNDED"
                        and snapped_box is not None
                        and snap_src.startswith("WINOCR")
                    ):
                        selected_boxes.append(
                            {
                                "id": "OCR",
                                "label": str(entry.get("text", target_id))[:24],
                                "bbox": snapped_box,
                                "grounding_status": g_status,
                            }
                        )
                        snap_srcs.append(snap_src)
                    else:
                        print(
                            f"[{_ts()}] ANNOTATE REJECTED target_id={target_id!r} "
                            f"src={snap_src} status={g_status}",
                            flush=True,
                        )
                box_ms = round((time.perf_counter() - t_box) * 1000, 2)
                snap_status = "HIT" if selected_boxes else "MISS"
                if target_ids and not selected_boxes:
                    answer = "I could not identify that target clearly. Please tell me which element you mean."
                vision_mode = f"GEMMA4+{','.join(snap_srcs) if snap_srcs else 'NONE'}"
                print(
                    f"[{_ts()}] PARALLEL DONE (gemma={vision_ms}ms | winocr={winocr_ms}ms | "
                    f"box_ms={box_ms}ms | in={p_tok},out={c_tok}) | snap={snap_status} "
                    f'targets={selected_boxes} reply="{answer}"',
                    flush=True,
                )
                print(
                    f"[{_ts()}] [ANNOTATION TRACE] user_text={transcript[:240]!r} "
                    f"elements={id_text[:1200]!r} raw_llm={getattr(gemma, 'last_raw_content', answer)[:1200]!r} "
                    f"chosen_target={target_ids!r} final_spoken={answer[:300]!r}",
                    flush=True,
                )
                print(
                    f"[{_ts()}] [SPEECH TRACE] raw_llm={getattr(gemma, 'last_raw_content', answer)[:1200]!r} "
                    f"learner_speech={answer[:300]!r} tts_input={answer[:300]!r}",
                    flush=True,
                )
            finally:
                await gemma.close()
        else:
            answer = "Screen frame capture nahi hua, kripya dobara boliye."
    else:
        answer = "Sarvam API key configured nahi hai."

    llm_ms = vision_ms

    # Fast Sarvam GPU box grounding when OCR produced no grounded boxes (normal & LOW_MEMORY_MODE).
    # Never ground unconfident non-locate turns; explicit locate requests always get bounded visual grounding.
    _asks_locate = bool(
        re.search(
            r"(?i)(kaha|kahan|where|show|dikha|highlight|mark|circle|outline|annotate|point|locate|click|tab|button|icon|menu|कहाँ|कहा|दिखा|हाइलाइट|बताओ|ક્યાં|બતાવ|હાઇલાઇટ)",
            f"{transcript} {answer}",
        )
    )
    _target_unconfident = ped_decision is not None and not ped_decision.target_confident
    if not selected_boxes and latest_bytes and answer and (_asks_locate or not _target_unconfident):
        _gemma_loc = SarvamGemmaVisionProvider(settings=settings)
        try:
            _loc_label, _loc_box, _loc_ms = await _gemma_loc.locate_target_box_direct(
                image_bytes=latest_bytes,
                user_question=transcript,
                tutor_reply=answer,
                timeout_seconds=6.0,
            )
            box_ms = round(box_ms + _loc_ms, 2)
            _cur_hash = hashlib.sha256(latest_bytes).hexdigest()[:16]
            if (
                _loc_box is not None
                and _loc_label
                and validate_grounding_box(
                    _loc_box,
                    "GEMMA_GPU_DIRECT",
                    label=_loc_label,
                    frame_hash=_cur_hash,
                    expected_frame_hash=_cur_hash,
                )
                == "GROUNDED"
            ):
                selected_boxes = [
                    {"id": "GEMMA_1", "label": _loc_label, "bbox": _loc_box}
                ]
                snap_status = "GEMMA_GPU_DIRECT"
                print(
                    f"[{_ts()}] [GEMMA GPU BOX] label={_loc_label!r} "
                    f"box={_loc_box} ms={_loc_ms}",
                    flush=True,
                )
            else:
                print(
                    f"[{_ts()}] [GEMMA GPU BOX] label=NONE ms={_loc_ms}",
                    flush=True,
                )
        except Exception as _loc_exc:
            print(
                f"[{_ts()}] [GEMMA GPU BOX ERROR] {type(_loc_exc).__name__}: {_loc_exc}",
                flush=True,
            )
        finally:
            await _gemma_loc.close()

    # Step 3: Build validated annotations (exact OCR or Gemma 4 GPU direct grounding)
    annotations: list[dict[str, object]] = []
    for item in selected_boxes:
        bbox = item["bbox"]
        badge = str(item["label"])[:24]
        annotations.append(
            {
                "annotation_type": "HIGHLIGHT",
                "badge_label": badge,
                "normalized_box": {
                    "nx1": bbox[0],
                    "ny1": bbox[1],
                    "nx2": bbox[2],
                    "ny2": bbox[3],
                },
                "visual_style": {
                    "stroke": "#38bdf8",
                    "fill": "rgba(56, 189, 248, 0.20)",
                    "strokeWidth": 3,
                    "badgeLabel": badge,
                },
            }
        )
    print(
        f"[{_ts()}] ANNOTATE : count={len(annotations)} snap={snap_status} "
        f"box_ms={box_ms}ms boxes={[b['bbox'] for b in selected_boxes]}",
        flush=True,
    )
    # Decide highlight confirmation strictly AFTER grounding (never claim then correct!)
    if answer:
        import re as _re

        _claim_pat = r"(?i)\b(i have highlighted|highlighted for you|i've highlighted)\b"
        if not annotations:
            answer = _re.sub(_claim_pat, "look at", answer).strip()
            answer = answer.replace("हाइलाइट कर दिया है", "देखें").replace("हाइलाइट किया है", "देखें")
            answer = answer.replace("हायलाइट केले आहे", "पहा").replace("હાઇલાઇટ કર્યું છે", "જુઓ")

    # Apply model-decided REPLY_LANG / STYLE / LOCK strictly BEFORE TTS synthesis!
    # Explicit UI selection (language_locked=True) always wins over STT/LLM guesses.
    if ped_decision is not None:
        if ped_decision.language_lock == "UNLOCK" and not active_lang_cfg.language_locked:
            active_lang_cfg.language_locked = False
        elif ped_decision.language_lock == "LOCK":
            active_lang_cfg.language_locked = True
        if ped_decision.reply_lang and ped_decision.reply_lang.upper() != "KEEP":
            can_switch = not active_lang_cfg.language_locked
            if can_switch:
                cand_code = _norm_lang(ped_decision.reply_lang)
                if cand_code in _SUPPORTED_LANGS:
                    if cp3_sess is not None and cand_code != effective_lang:
                        cp3_sess = _CP3_SESSIONS.switch_teaching_language(session_id, cand_code)
                        active_lang_cfg = cp3_sess.compiled_lesson_context.language_config
                        if ped_decision.language_lock == "LOCK":
                            active_lang_cfg.language_locked = True
                    elif cp3_sess is None and cand_code != effective_lang:
                        _was_locked = active_lang_cfg.language_locked
                        active_lang_cfg = _resolve_lang_cfg(cand_code)
                        active_lang_cfg.language_locked = _was_locked
                        _ff_store[session_id] = active_lang_cfg
                    if cand_code != effective_lang:
                        lang_reason = (
                            "explicit_lock"
                            if ped_decision.language_lock == "LOCK"
                            else "explicit_unlock"
                            if ped_decision.language_lock == "UNLOCK"
                            else "explicit_or_model_switch"
                        )
                    effective_lang = cand_code
                else:
                    print(
                        f"[{_ts()}] [LANG UNSUPPORTED] requested={ped_decision.reply_lang} "
                        f"keeping={effective_lang}",
                        flush=True,
                    )
        if ped_decision.reply_style and ped_decision.reply_style != "KEEP":
            active_lang_cfg.current_style = ped_decision.reply_style
    session.language = effective_lang
    print(
        f"[{_ts()}] [LANG] stt={det_lang} prob={det_prob} "
        f"reply_lang={effective_lang} style={active_lang_cfg.current_style} "
        f"locked={active_lang_cfg.language_locked} reason={lang_reason} "
        f"tts_lang={effective_lang}",
        flush=True,
    )

    # Step 4: Low-latency Bulbul v4 Flash WebSocket TTS (fallback to Bulbul v3 REST only on error)
    from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import contains_json_fragment
    from backend.app.modules.m07_8_live_conversation.streaming_segmenter import trim_to_sentence_boundary
    if contains_json_fragment(answer):
        flight.record(session_id, client_turn_id, "parser_failure", reason="json_fragment_blocked_before_fallback_tts", speech=answer)
        answer = ""
        ped_decision = None
    if answer:
        answer = trim_to_sentence_boundary(answer, truncated=False)
    audio_b64: str | None = None
    audio_mime = "audio/mpeg"
    tts_ttfa_ms: float | None = None
    tts_ms: float | None = None
    if _is_sarvam_configured(settings) and answer:
        flight.record(session_id, client_turn_id, "output", caption=answer, tts_input=answer)
        audio_b64, tts_ttfa_ms, tts_ms, audio_mime, _mdl, _spk = await _synthesize_unified_tts(
            settings=settings,
            text=answer,
            language_code=effective_lang,
        )
        flight.record(session_id, client_turn_id, "tts_first_audio", first_audio_ms=tts_ttfa_ms, total_ms=tts_ms, model=_mdl)
        session.last_audio_base64 = audio_b64
        print(
            f"[{_ts()}] [ASK-LIVE AUDIO] b64_len={len(audio_b64 or '')} mime={audio_mime}",
            flush=True,
        )

    if cp3_sess is not None and answer:
        if client_turn_id and ped_decision is not None and ped_decision.steps:
            _register_delivery(
                session_id,
                turn_seq,
                {
                    "phrases": {i: step.say for i, step in enumerate(ped_decision.steps, 1)},
                    "played": set(),
                    "decision": ped_decision,
                    "interrupted": False,
                    "learner": transcript,
                    "observation": f"app={detected_app} tab={active_tab}",
                },
            )
        elif ped_decision is not None:
            cp3_sess, ped_advanced = _CP3_SESSIONS.apply_pedagogical_decision(
                session_id=session_id,
                decision=ped_decision,
                learner_text=transcript,
                observed_summary=f"app={detected_app} boxes={len(annotations)}",
                turn_seq=turn_seq,
            )
        else:
            _CP3_SESSIONS.record_conversation_turn(
                session_id=session_id,
                learner_text=transcript,
                tutor_reply=answer,
                turn_seq=turn_seq,
                observed_summary=f"app={detected_app} boxes={len(annotations)}",
            )

        _queue_session_snapshot(cp3_sess)

    total_ms = round((time.perf_counter() - t_total) * 1000, 1)
    print(
        f"[{_ts()}] TOTAL={total_ms}ms "
        f"(stt={stt_ms}ms | pf_wait={prefetch_wait_ms}ms | snap={snapshot_ms}ms | "
        f"ocr={ocr_stage_ms}ms | ret_wait={retrieval_wait_ms}ms | "
        f"{vision_mode}={llm_ms}ms | box={box_ms}ms | "
        f"tts_ttfa={tts_ttfa_ms}ms | tts_total={tts_ms}ms)",
        flush=True,
    )
    print("===================================================\n", flush=True)
    # Build per-step validated annotations for multi-step conversational playback
    steps_payload: list[dict[str, object]] = []
    if ped_decision is not None and ped_decision.steps:
        from backend.app.modules.m07_10_visual_teaching.box_snapper import (
            validate_grounding_box as _val_box,
        )

        for st in ped_decision.steps:
            st_anns: list[dict[str, object]] = []
            for item in st.selected_boxes:
                bbox = item["bbox"]
                badge = str(item["label"])[:24]
                if _val_box(bbox, "WINOCR_EXACT", label=badge) != "GROUNDED":
                    continue
                st_anns.append(
                    {
                        "annotation_type": "HIGHLIGHT",
                        "badge_label": badge,
                        "normalized_box": {
                            "nx1": bbox[0],
                            "ny1": bbox[1],
                            "nx2": bbox[2],
                            "ny2": bbox[3],
                        },
                        "visual_style": {
                            "stroke": "#38bdf8",
                            "fill": "rgba(56, 189, 248, 0.20)",
                            "strokeWidth": 3,
                            "badgeLabel": badge,
                        },
                    }
                )
            steps_payload.append(
                {
                    "say": st.say,
                    "annotations": st_anns,
                    "next_mode": st.next_mode.value,
                }
            )
    if not steps_payload and answer:
        steps_payload.append(
            {"say": answer, "annotations": annotations, "next_mode": "WAIT_ANSWER"}
        )

    return {
        "transcript": transcript,
        "turn_seq": turn_seq,
        "language_code": effective_lang,
        "stt_detected_language": det_lang,
        "teaching_language_name": active_lang_cfg.teaching_language_name,
        "preferred_script": active_lang_cfg.preferred_script,
        "answer": answer,
        "next_mode": ped_decision.next_mode.value if ped_decision else "WAIT_ANSWER",
        "steps": steps_payload,
        "pedagogical_action": ped_decision.action.value if ped_decision else None,
        "learner_intent": ped_decision.intent.value if ped_decision else None,
        "assessment_status": ped_decision.assessment_status.value if ped_decision else None,
        "teaching_state": cp3_sess.current_teaching_state.value if cp3_sess else None,
        "state_version": cp3_sess.state_version if cp3_sess else None,
        "advanced": ped_advanced,
        "annotations": annotations,
        "audio_base64": audio_b64,
        "audio_mime": audio_mime,
        "detected_app": detected_app,
        "active_tab": active_tab,
        "stt_ms": stt_ms,
        "ocr_ms": 0.0,
        "llm_ms": llm_ms,
        "tts_ttfa_ms": tts_ttfa_ms,
        "tts_ms": tts_ms,
        "total_ms": total_ms,
    }


@router.get("/api/v1/demo/activity")
async def get_demo_activity(
    session_id: str = "default",
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active session identifier.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Return latest honest status per Sarvam product plus recent activity list.

    Output:
        dict[str, object]:
            `latest` map and `history` list of real provider calls.

    Edge Cases Considered:
        - Shows `READY` or `NOT_CONFIGURED` honestly before any API call executes.
    """
    configured = _is_sarvam_configured(settings)
    latest = _ACTIVITY_TRACKER.latest_by_product(session_id, configured=configured)
    return {
        "latest": {k: v.model_dump(mode="json") for k, v in latest.items()},
        "history": [e.model_dump(mode="json") for e in _ACTIVITY_TRACKER.list_recent(session_id)],
    }


@router.post("/api/v1/demo/reset", response_model=DemoSessionState)
async def reset_demo(session_id: str = "default") -> DemoSessionState:
    """
    Input:
        session_id (str):
            Active session ID to reset.

    Processing:
        1. Reset session state and clear its activity log.

    Output:
        DemoSessionState:
            Freshly reset session state.

    Edge Cases Considered:
        - Keeps selected language intact.
    """
    _ACTIVITY_TRACKER.clear_session(session_id)
    return _SESSION_MANAGER.reset_session(session_id)


@router.post("/api/v1/demo/session/stop")
async def stop_demo_session(session_id: str = "default") -> dict[str, object]:
    """
    Input:
        session_id (str):
            Session ID to stop.

    Processing:
        1. Deactivate session and purge cached audio.

    Output:
        dict[str, object]:
            Stop confirmation.

    Edge Cases Considered:
        - Safe if session was already stopped or never existed.
    """
    _SESSION_MANAGER.stop_session(session_id)
    return {"session_id": session_id, "status": "stopped"}
