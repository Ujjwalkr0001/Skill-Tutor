"""Verified Sarvam WebSocket streaming endpoints and configuration helpers."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import time
from contextlib import asynccontextmanager
from typing import Any

from backend.app.core.config import AppSettings

SARVAM_TTS_WS_URL = "wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash"
SARVAM_TTS_STREAM_MODEL = "bulbul:v4-flash"
SARVAM_TTS_V4_DEFAULT_SPEAKER = "shubh_enhi_ads"
SARVAM_STT_WS_URL = "wss://api.sarvam.ai/speech-to-text/ws"
SARVAM_STT_STREAM_MODEL = "saaras:v4"


def build_sarvam_tts_ws_config(
    language_code: str = "hi-IN",
    speaker: str = SARVAM_TTS_V4_DEFAULT_SPEAKER,
    pace: float = 1.0,
    output_audio_codec: str = "mp3",
) -> dict[str, Any]:
    """
    Input:
        language_code (str):
            BCP-47 target language code (`hi-IN`, `en-IN`, etc.).
        speaker (str):
            Verified Sarvam `bulbul:v4-flash` persona speaker identifier
            configured Bulbul v4 persona identifier.
        pace (float):
            Speaking speed multiplier (0.5–2.0).
        output_audio_codec (str):
            Streamed output codec (`mp3` or `wav`).

    Processing:
        1. Build the official initial configuration frame required by
           `wss://api.sarvam.ai/text-to-speech/ws`.

    Output:
        dict[str, Any]:
            JSON-serializable WebSocket config message.

    Edge Cases Considered:
        - Clamps `pace` safely inside `[0.5, 2.0]`.
    """
    clamped_pace = max(0.5, min(2.0, float(pace)))
    return {
        "type": "config",
        "data": {
            "target_language_code": language_code,
            "speaker": speaker,
            "pace": clamped_pace,
            "output_audio_codec": output_audio_codec,
        },
    }


@asynccontextmanager
async def bulbul_connection(settings: AppSettings):
    """
    Input:
        Project Sarvam settings.
    Processing:
        Open one cancellable socket for sequential phrase synthesis within a turn.
    Output:
        A connected socket, closed on completion or cancellation.
    Edge Cases Considered:
        Missing credentials or connection failures propagate to the existing fallback.
    """
    import websockets

    if settings.sarvam_api_key is None:
        raise RuntimeError("SARVAM_API_KEY is not configured.")
    async with websockets.connect(
        f"wss://api.sarvam.ai/text-to-speech/ws?model={settings.sarvam_tts_model}&send_completion_event=true",
        additional_headers={"Api-Subscription-Key": settings.sarvam_api_key.get_secret_value()},
        open_timeout=5.0,
        close_timeout=2.0,
        ping_interval=20.0,
        ping_timeout=10.0,
    ) as ws:
        yield ws


async def synthesize_connected_phrase(ws: Any, text: str, config: dict | None = None):
    """
    Input:
        An exclusively owned socket, one validated phrase and optional initial voice config.
    Processing:
        Flush the phrase and consume audio through its provider completion event.
    Output:
        Playable MP3, synthesis first-byte milliseconds, total milliseconds and MIME.
    Edge Cases Considered:
        Fail a truncated flush so partial output cannot bleed into the following phrase.
    """
    t0 = time.perf_counter()
    if config:
        await ws.send(json.dumps(config))
    await ws.send(json.dumps({"type": "text", "data": {"text": text}}))
    await ws.send(json.dumps({"type": "flush"}))
    audio = bytearray()
    first = 0.0
    async for message in ws:
        frame = json.loads(message)
        if frame.get("type") == "audio" and frame.get("data", {}).get("audio"):
            if not audio:
                first = (time.perf_counter() - t0) * 1000
            audio.extend(base64.b64decode(frame["data"]["audio"]))
        elif frame.get("type") == "error":
            raise RuntimeError("Bulbul phrase synthesis failed")
        elif frame.get("type") == "event" and audio:
            return (
                base64.b64encode(audio).decode("ascii"),
                first,
                (time.perf_counter() - t0) * 1000,
                "audio/mpeg",
            )
    raise RuntimeError("Bulbul socket closed before phrase completion")


async def synthesize_bulbul_v4_ws(
    settings: AppSettings,
    text: str,
    language_code: str | None = None,
    speaker: str | None = None,
    pace: float = 1.08,
    timeout_seconds: float = 12.0,
) -> tuple[str, float, float, str]:
    """
    Input:
        settings (AppSettings):
            Application settings supplying `sarvam_api_key` (never logged).
        text (str):
            Clean spoken text (never raw JSON or `BOX:` coordinates).
        language_code (str):
            BCP-47 language code (`hi-IN`, `en-IN`).
        speaker (str):
            Verified `bulbul:v4-flash` persona speaker ID (default `shubh_enhi_ads`).
        pace (float):
            Speaking speed multiplier (0.5–2.0).
        timeout_seconds (float):
            Hard timeout guarding against stalled WebSocket responses.

    Processing:
        1. Open WebSocket to `wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash`
           with `send_completion_event=true` and `Api-Subscription-Key` header.
        2. Send `config`, `text`, and `flush` frames.
        3. Record exact `ttfa_ms` when the first audio chunk arrives and collect raw bytes.
        4. Base64-encode concatenated MP3 bytes for native browser/Electron playback.

    Output:
        tuple[str, float, float, str]:
            `(audio_base64, ttfa_ms, total_ms, "audio/mpeg")`.

    Edge Cases Considered:
        - Raises `RuntimeError` cleanly if API key is missing, socket errors, or audio empty.
    """
    t0 = time.perf_counter()
    language_code = language_code or settings.default_teaching_language
    speaker = speaker or settings.sarvam_tts_speaker
    async with asyncio.timeout(timeout_seconds), bulbul_connection(settings) as ws:
        connected_ms = (time.perf_counter() - t0) * 1000
        audio, first, _, mime = await synthesize_connected_phrase(
            ws, text, build_sarvam_tts_ws_config(language_code, speaker, pace)
        )
    return audio, first + connected_ms, (time.perf_counter() - t0) * 1000, mime


def describe_streaming_capabilities(settings: AppSettings) -> dict[str, object]:
    """
    Input:
        settings (AppSettings):
            Application settings indicating whether `SARVAM_API_KEY` is configured.

    Processing:
        1. Return honest metadata describing verified Sarvam streaming endpoints
           and active fallback behavior without leaking secrets.

    Output:
        dict[str, object]:
            Streaming capability summary for diagnostics and `/api/v1/live/status`.

    Edge Cases Considered:
        - Distinguishes REST fallback from active WebSocket streaming transparently.
    """
    configured = settings.sarvam_api_key is not None and bool(
        settings.sarvam_api_key.get_secret_value().strip()
    )
    return {
        "sarvam_configured": configured,
        "tts_ws_url": SARVAM_TTS_WS_URL,
        "tts_stream_model": SARVAM_TTS_STREAM_MODEL,
        "stt_ws_url": SARVAM_STT_WS_URL,
        "stt_stream_model": SARVAM_STT_STREAM_MODEL,
        "active_runtime_mode": (
            "persistent_tts_ws" if configured and os.getenv("PERSISTENT_TTS", "true").lower() != "false" else
            "rest_low_latency_with_ws_control" if configured else "unconfigured"
        ),
        "notes": [
            "Sarvam Bulbul WS (bulbul:v4-flash) and Saaras WS (saaras:v4) endpoints verified.",
            "Persistent TTS and realtime STT are independently feature-flagged with REST fallbacks.",
        ],
    }
