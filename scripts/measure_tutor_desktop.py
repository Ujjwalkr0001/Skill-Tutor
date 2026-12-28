"""Measure VAD to first playing with a synthetic microphone and isolated live backend."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import uvicorn
from backend.app.core.config import get_settings
from backend.app.modules.m07_5_demo import router as voice
from backend.app.modules.m12_checkpoint3.lesson_runtime import SESSION_MANAGER
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from tests.unit.test_module28_1_teaching_plan import _make_ctx

ROOT = Path(__file__).resolve().parents[1]


async def measure() -> None:
    """
    Input:
        Project-configured providers, FFmpeg, installed Electron and synthetic learner speech.
    Processing:
        Run isolated loopback server, real VAD/STT/reasoning/TTS and Chromium audio playback.
    Output:
        Three speech-end-to-playing observations using the renderer monotonic clock.
    Edge Cases Considered:
        No real microphone or desktop capture. Fix the screen context to a warm fixture.
        Isolate the browser profile and disable durable session writes for test sessions.
    """
    os.environ["M27_DURABLE_SESSION_MEMORY_ENABLED"] = "false"
    app = FastAPI()
    app.include_router(voice.router)
    companion = ROOT / "desktop-companion"
    stub = """<script>window.hunarverseDesktop = {onShortcutMute(){},onShortcutPTT(){},
        listCaptureSources: async()=>[],updateAnnotations(){},clearAnnotations(){}};</script>"""

    @app.get("/")
    async def page() -> HTMLResponse:
        """
        Input:
            Isolated renderer request.
        Processing:
            Serve the normal UI with test desktop bindings.
        Output:
            Companion HTML.
        Edge Cases Considered:
            Capture sources are empty so personal screen data cannot enter the measurement.
        """
        html = (companion / "overlay.html").read_text(encoding="utf8")
        return HTMLResponse(html.replace("<head>", "<head>" + stub))

    @app.get("/overlay.js")
    async def overlay() -> Response:
        """
        Input:
            Renderer script request.
        Processing:
            Point the production overlay at the isolated loopback server.
        Output:
            Normal production JavaScript with a substituted test origin.
        Edge Cases Considered:
            Leaves the developer's running server and lesson untouched.
        """
        js = (companion / "overlay.js").read_text(encoding="utf8")
        return Response(js.replace("http://127.0.0.1:8000", origin), media_type="text/javascript")

    @app.middleware("http")
    async def warm_fixture(request, call_next):
        """
        Input:
            Incoming voice request.
        Processing:
            Refresh only the synthetic screen cache at upload time.
        Output:
            Normal production route response.
        Edge Cases Considered:
            Excludes real perception cost from this warm-path benchmark.
        """
        if request.url.path.endswith("ask-live-stream"):
            voice._PREFETCH_CACHE[sid] = (
                time.monotonic(),
                "fixture",
                "Blank practice sheet",
                {},
                "",
            )
            voice._PREFETCH_LUMA[sid] = [0.0] * 2304
        return await call_next(request)

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    server_task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        with tempfile.TemporaryDirectory(prefix="hunarverse-voice-") as directory:
            tmp = Path(directory)
            audio, *_ = await voice._synthesize_unified_tts(
                get_settings(), "How do I identify the main toolbar?", "en-IN"
            )
            (tmp / "question.mp3").write_bytes(base64.b64decode(audio))
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-i",
                    str(tmp / "question.mp3"),
                    "-af",
                    "adelay=1600,apad=pad_dur=75",
                    "-ar",
                    "48000",
                    "-ac",
                    "1",
                    str(tmp / "question.wav"),
                ],
                check=True,
            )
            for trial in range(3):
                session = SESSION_MANAGER.create_session(_make_ctx())
                sid = session.session_id
                env = dict(
                    os.environ,
                    HUNARVERSE_TEST_ORIGIN=origin,
                    HUNARVERSE_TEST_SESSION=sid,
                    HUNARVERSE_TEST_WAV=str(tmp / "question.wav"),
                )
                env.pop("ELECTRON_RUN_AS_NODE", None)
                result = await asyncio.to_thread(
                    subprocess.run,
                    [
                        str(companion / "node_modules/electron/dist/electron.exe"),
                        str(ROOT / "scripts/verify_tutor_playback.cjs"),
                        "--disable-gpu",
                        f"--user-data-dir={tmp / str(trial)}",
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=125,
                )
                print(
                    json.dumps(
                        {
                            "trial": trial + 1,
                            "exit": result.returncode,
                            "result": result.stdout.strip(),
                            "error": result.stderr.strip()[-400:],
                        }
                    ),
                    flush=True,
                )
                result.check_returncode()
    finally:
        server.should_exit = True
        await server_task


if __name__ == "__main__":
    asyncio.run(measure())
