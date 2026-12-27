"""Verified Sarvam WebSocket streaming endpoints and configuration helpers."""

from __future__ import annotations

import base64
import json
import time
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
            (note: v3 flat names like `priya` are rejected by `bulbul:v4-flash`).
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


async def synthesize_bulbul_v4_ws(
    settings: AppSettings,
    text: str,
    language_code: str = "hi-IN",
    speaker: str = SARVAM_TTS_V4_DEFAULT_SPEAKER,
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
    import asyncio

    import websockets

    if settings.sarvam_api_key is None or not settings.sarvam_api_key.get_secret_value().strip():
        raise RuntimeError("SARVAM_API_KEY is not configured.")
    key = settings.sarvam_api_key.get_secret_value().strip()
    url = f"{SARVAM_TTS_WS_URL}&send_completion_event=true"

    t0 = time.perf_counter()
    ttfa_ms = 0.0
    raw_audio = bytearray()

    async with asyncio.timeout(timeout_seconds):
        async with websockets.connect(
            url,
            additional_headers={"Api-Subscription-Key": key},
            open_timeout=5.0,
            close_timeout=2.0,
        ) as ws:
            await ws.send(
                json.dumps(
                    build_sarvam_tts_ws_config(
                        language_code=language_code,
                        speaker=speaker,
                        pace=pace,
                        output_audio_codec="mp3",
                    )
                )
            )
            await ws.send(json.dumps({"type": "text", "data": {"text": text}}))
            await ws.send(json.dumps({"type": "flush"}))

            async for msg in ws:
                data = json.loads(msg)
                mtype = data.get("type")
                if mtype == "audio":
                    chunk_b64 = data.get("data", {}).get("audio", "")
                    if chunk_b64:
                        if ttfa_ms == 0.0:
                            ttfa_ms = round((time.perf_counter() - t0) * 1000, 1)
                        raw_audio.extend(base64.b64decode(chunk_b64))
                elif mtype == "event":
                    break
                elif mtype == "error":
                    raise RuntimeError(f"Bulbul v4 WS error: {data}")

    if not raw_audio:
        raise RuntimeError("Bulbul v4 WS returned empty audio.")
    total_ms = round((time.perf_counter() - t0) * 1000, 1)
    return base64.b64encode(bytes(raw_audio)).decode("ascii"), ttfa_ms, total_ms, "audio/mpeg"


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
    configured = (
        settings.sarvam_api_key is not None
        and bool(settings.sarvam_api_key.get_secret_value().strip())
    )
    return {
        "sarvam_configured": configured,
        "tts_ws_url": SARVAM_TTS_WS_URL,
        "tts_stream_model": SARVAM_TTS_STREAM_MODEL,
        "stt_ws_url": SARVAM_STT_WS_URL,
        "stt_stream_model": SARVAM_STT_STREAM_MODEL,
        "active_runtime_mode": (
            "rest_low_latency_with_ws_control" if configured else "unconfigured"
        ),
        "notes": [
            "Sarvam Bulbul WS (bulbul:v4-flash) and Saaras WS (saaras:v4) endpoints verified.",
            "Live call UI currently uses continuous Web Audio VAD + REST synthesis fallback.",
        ],
    }
