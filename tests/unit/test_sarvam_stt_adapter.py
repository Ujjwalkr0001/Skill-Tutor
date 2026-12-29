"""Browser microphone upload regression checks for Saaras REST transcription."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from pydantic import SecretStr

from backend.app.modules.m07_5_demo import sarvam_adapters


def test_webm_upload_normalizes_mime_and_retries_as_wav(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class Response:
        def __init__(self, status_code: int, data: dict[str, object]) -> None:
            self.status_code = status_code
            self.data = data

        def json(self) -> dict[str, object]:
            return self.data

    class Client:
        def __init__(self, **kwargs: object) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def post(self, url: str, **kwargs: object) -> Response:
            calls.append({"url": url, **kwargs})
            if len(calls) == 1:
                return Response(400, {"error": {"code": "invalid_audio"}})
            return Response(200, {"transcript": "hello", "language_code": "en-IN"})

    async def convert(_: bytes) -> bytes:
        return b"RIFF-valid-wav-placeholder"

    monkeypatch.setattr(sarvam_adapters.httpx, "AsyncClient", Client)
    monkeypatch.setattr(sarvam_adapters, "_webm_to_wav", convert)
    settings = SimpleNamespace(sarvam_api_key=SecretStr("test-key"))

    transcript, language, _, _ = asyncio.run(
        sarvam_adapters.transcribe_learner_audio(
            settings,
            audio_bytes=b"webm recording",
            filename="question.webm",
            content_type="audio/webm;codecs=opus",
            language_code="unknown",
        )
    )

    assert (transcript, language) == ("hello", "en-IN")
    assert len(calls) == 2
    assert calls[0]["files"]["file"][2] == "audio/webm"
    assert calls[1]["files"]["file"][2] == "audio/wav"
    assert calls[1]["data"]["model"] == "saaras:v4"
