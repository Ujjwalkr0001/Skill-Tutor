"""Live async HTTP adapters for Sarvam Bulbul v3 TTS, Saaras v4 STT, and Sarvam LLM."""

from __future__ import annotations

import base64
import asyncio
import io
import subprocess
import time
import wave

import httpx

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError, ProviderError

BULBUL_ENDPOINT = "https://api.sarvam.ai/text-to-speech"
BULBUL_MODEL = "bulbul:v3"
SAARAS_ENDPOINT = "https://api.sarvam.ai/speech-to-text"
SAARAS_MODEL = "saaras:v4"
LLM_ENDPOINT = "https://api.sarvam.ai/v2/chat/completions"
LLM_MODEL = "sarvam-105b-conversations"


async def _webm_to_wav(audio_bytes: bytes) -> bytes | None:
    """Convert a rejected browser WebM clip to a standard 16 kHz mono WAV."""
    if len(audio_bytes) > 4_000_000:
        return None
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
                "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
            ],
            input=audio_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=8,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout:
        return None
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(result.stdout)
    return output.getvalue()


def validate_sarvam_api_key(settings: AppSettings) -> str:
    """
    Input:
        settings (AppSettings):
            Validated application settings containing `sarvam_api_key`.

    Processing:
        1. Extract `sarvam_api_key` safely without logging it.
        2. Raise `ConfigurationError` if missing or blank.

    Output:
        str:
            Non-empty Sarvam subscription API key.

    Edge Cases Considered:
        - Never exposes the key value in error messages.
    """
    if settings.sarvam_api_key is None:
        raise ConfigurationError(
            message="SARVAM_API_KEY is not configured in .env.",
            details={"missing_setting": "SARVAM_API_KEY"},
        )
    key = settings.sarvam_api_key.get_secret_value().strip()
    if not key:
        raise ConfigurationError(
            message="SARVAM_API_KEY is empty.",
            details={"missing_setting": "SARVAM_API_KEY"},
        )
    return key


def decode_sarvam_audio_response(payload: dict[str, object]) -> str:
    """
    Input:
        payload (dict[str, object]):
            Parsed JSON response from Sarvam Bulbul TTS API.

    Processing:
        1. Extract the `audios` array and join base64 WAV chunks.
        2. Validate base64 decodes cleanly to non-empty bytes.

    Output:
        str:
            Base64-encoded WAV audio string ready for browser playback.

    Edge Cases Considered:
        - Raises ProviderError if `audios` is missing, empty, or invalid base64.
    """
    audios = payload.get("audios")
    if not isinstance(audios, list) or not audios:
        raise ProviderError(
            message="Sarvam Bulbul response contained no audio.",
            details={"provider": "sarvam", "model": BULBUL_MODEL},
        )
    b64_data = "".join(str(chunk) for chunk in audios).strip()
    try:
        raw = base64.b64decode(b64_data, validate=True)
    except Exception as exc:
        raise ProviderError(
            message="Sarvam Bulbul returned invalid base64 audio.",
            details={"provider": "sarvam"},
        ) from exc
    if not raw:
        raise ProviderError(
            message="Sarvam Bulbul returned empty WAV bytes.",
            details={"provider": "sarvam"},
        )
    return b64_data


async def synthesize_sarvam_speech(
    settings: AppSettings,
    text: str,
    language_code: str | None = None,
    speaker: str | None = None,
    timeout_seconds: float = 20.0,
) -> tuple[str, float, str | None]:
    """
    Input:
        settings (AppSettings):
            Application settings supplying `sarvam_api_key`.
        text (str):
            Spoken feedback string to synthesize.
        language_code (str):
            Target BCP-47 language code (e.g., `hi-IN`, `en-IN`).
        speaker (str | None):
            Optional session/configured speaker identifier.
        timeout_seconds (float):
            Request timeout in seconds.

    Processing:
        1. Validate API key and non-empty text.
        2. Send real POST request to `https://api.sarvam.ai/text-to-speech`.
        3. Measure wall-clock latency in milliseconds.
        4. Validate and return base64 WAV audio + latency + request_id.

    Output:
        tuple[str, float, str | None]:
            `(audio_base64, latency_ms, request_id)`.

    Edge Cases Considered:
        - Converts HTTP/network errors into safe `ProviderError` without leaking API key.
    """
    key = validate_sarvam_api_key(settings)
    language_code = language_code or settings.default_teaching_language
    speaker = speaker or settings.sarvam_tts_speaker
    clean_text = text.strip()
    if not clean_text:
        raise ProviderError(message="Cannot synthesize empty speech text.")

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                BULBUL_ENDPOINT,
                headers={"api-subscription-key": key},
                json={
                    "text": clean_text,
                    "target_language_code": language_code,
                    "speaker": speaker,
                    "model": settings.sarvam_tts_model,
                },
            )
    except httpx.TimeoutException as exc:
        raise ProviderError(
            message="Sarvam Bulbul TTS request timed out.",
            details={"provider": "sarvam", "model": BULBUL_MODEL},
        ) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(
            message=f"Sarvam Bulbul TTS network error: {exc}",
            details={"provider": "sarvam"},
        ) from exc

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    if resp.status_code != 200:
        raise ProviderError(
            message=f"Sarvam Bulbul TTS failed (HTTP {resp.status_code}).",
            details={"status": str(resp.status_code), "model": BULBUL_MODEL},
        )
    data = resp.json()
    audio_b64 = decode_sarvam_audio_response(data)
    request_id = str(data["request_id"]) if data.get("request_id") else None
    return audio_b64, latency_ms, request_id


async def transcribe_learner_audio(
    settings: AppSettings,
    audio_bytes: bytes,
    filename: str = "question.webm",
    content_type: str = "audio/webm",
    language_code: str = "hi-IN",
    timeout_seconds: float = 20.0,
) -> tuple[str, str | None, float | None, float]:
    """
    Input:
        settings (AppSettings):
            Application settings supplying `sarvam_api_key`.
        audio_bytes (bytes):
            Raw recorded microphone audio bytes.
        filename (str):
            Multipart upload filename hint.
        content_type (str):
            MIME type of the recorded audio clip.
        language_code (str):
            Expected BCP-47 language code (or `unknown` for auto-detect).
        timeout_seconds (float):
            HTTP request timeout in seconds.

    Processing:
        1. Validate API key and non-empty audio payload.
        2. Send real multipart POST to `https://api.sarvam.ai/speech-to-text` (`saaras:v4`).
        3. Measure latency and return transcript + language info.

    Output:
        tuple[str, str | None, float | None, float]:
            `(transcript, detected_language_code, language_probability, latency_ms)`.

    Edge Cases Considered:
        - Raises `ProviderError` on empty recordings, timeouts, or non-200 responses.
    """
    key = validate_sarvam_api_key(settings)
    if not audio_bytes:
        raise ProviderError(message="Recorded audio file is empty.")

    clean_type = content_type.split(";", 1)[0].strip().lower() or "audio/webm"
    payload = {"model": SAARAS_MODEL, "language_code": language_code, "mode": "codemix"}
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                SAARAS_ENDPOINT,
                headers={"api-subscription-key": key},
                files={"file": (filename, audio_bytes, clean_type)},
                data=payload,
            )
            if resp.status_code == 400 and clean_type in {"audio/webm", "video/webm"}:
                wav_bytes = await _webm_to_wav(audio_bytes)
                if wav_bytes:
                    resp = await client.post(
                        SAARAS_ENDPOINT,
                        headers={"api-subscription-key": key},
                        files={"file": ("question.wav", wav_bytes, "audio/wav")},
                        data=payload,
                    )
    except httpx.TimeoutException as exc:
        raise ProviderError(
            message="Sarvam Saaras STT request timed out.",
            details={"provider": "sarvam", "model": SAARAS_MODEL},
        ) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(
            message=f"Sarvam Saaras STT network error: {exc}",
            details={"provider": "sarvam"},
        ) from exc

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    if resp.status_code != 200:
        try:
            provider_error = resp.json().get("error") or {}
            provider_code = str(provider_error.get("code") or "")[:80]
            provider_message = str(provider_error.get("message") or "")[:180]
        except (ValueError, AttributeError, TypeError):
            provider_code = ""
            provider_message = ""
        print(
            f"[STT ERROR] status={resp.status_code} code={provider_code!r} "
            f"message={provider_message!r} mime={clean_type} bytes={len(audio_bytes)}",
            flush=True,
        )
        raise ProviderError(
            message=f"Sarvam Saaras STT failed (HTTP {resp.status_code}).",
            details={"status": str(resp.status_code), "model": SAARAS_MODEL},
        )
    data = resp.json()
    transcript = str(data.get("transcript", "")).strip()
    det_lang = str(data["language_code"]) if data.get("language_code") else None
    raw_prob = data.get("language_probability")
    prob = float(raw_prob) if raw_prob is not None else None
    return transcript, det_lang, prob, latency_ms


async def generate_sarvam_reasoning_response(
    settings: AppSettings,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 120,
    timeout_seconds: float = 15.0,
    temperature: float = 0.2,
) -> tuple[str, float]:
    """
    Input:
        settings (AppSettings):
            Application settings supplying `sarvam_api_key`.
        system_prompt (str):
            Concise tutor role & safety instructions.
        user_prompt (str):
            Grounded lesson state, expected vs observed conditions, or learner question.
        max_tokens (int):
            Response token cap to keep spoken feedback crisp.
        timeout_seconds (float):
            HTTP request timeout in seconds.

    Processing:
        1. Validate API key.
        2. Send real POST request to `https://api.sarvam.ai/v2/chat/completions`
           using `sarvam-105b-conversations`.
        3. Measure latency and return assistant reply text.

    Output:
        tuple[str, float]:
            `(assistant_text, latency_ms)`.

    Edge Cases Considered:
        - Handles timeouts and non-200 errors cleanly via `ProviderError`.
    """
    key = validate_sarvam_api_key(settings)
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(
                LLM_ENDPOINT,
                headers={
                    "api-subscription-key": key,
                    "Authorization": f"Bearer {key}",
                },
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
            )
    except httpx.TimeoutException as exc:
        raise ProviderError(
            message="Sarvam LLM request timed out.",
            details={"provider": "sarvam", "model": LLM_MODEL},
        ) from exc
    except httpx.HTTPError as exc:
        raise ProviderError(
            message=f"Sarvam LLM network error: {exc}",
            details={"provider": "sarvam"},
        ) from exc

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    if resp.status_code != 200:
        raise ProviderError(
            message=f"Sarvam LLM failed (HTTP {resp.status_code}).",
            details={"status": str(resp.status_code), "model": LLM_MODEL},
        )
    data = resp.json()
    choices = data.get("choices") or []
    content = str(choices[0]["message"]["content"]).strip() if choices else ""
    if not content:
        raise ProviderError(message="Sarvam LLM returned empty content.")
    return content, latency_ms
