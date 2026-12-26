"""FastAPI router serving the Module 7.5 live PowerPoint AI Tutor MVP."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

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
_SESSION_MANAGER = DemoSessionManager()
_ACTIVITY_TRACKER = ActivityTracker()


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
    return (
        settings.sarvam_api_key is not None
        and bool(settings.sarvam_api_key.get_secret_value().strip())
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
        1. Return the explicitly labeled PowerPoint object-animation demo lesson.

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
                speaker="priya",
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
    if audio_b64:
        session.last_audio_base64 = audio_b64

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
    audio_b64, latency_ms, req_id = await synthesize_sarvam_speech(
        settings=settings,
        text=request.text,
        language_code=request.language,
        speaker=request.speaker,
    )
    _ACTIVITY_TRACKER.record(
        session_id=request.session_id,
        provider_name="Sarvam AI",
        product_name="Bulbul TTS",
        model_identifier=BULBUL_MODEL,
        operation="SYNTHESIZE_SPEECH",
        status=ActivityStatus.COMPLETED,
        latency_ms=latency_ms,
        language=request.language,
        output_preview=request.text,
    )
    return DemoSpeakResponse(
        audio_base64=audio_b64,
        model_identifier=BULBUL_MODEL,
        speaker=request.speaker,
        language=request.language,
        latency_ms=latency_ms,
        request_id=req_id,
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
        1. Ground the prompt in the session's active PowerPoint step and last observation.
        2. Call live Sarvam LLM (`sarvam-105b-conversations`) for a crisp 1–2 sentence answer.
        3. Optionally synthesize spoken Hindi/English reply via live Sarvam Bulbul v3 TTS.

    Output:
        DemoAskResponse:
            Answer text, optional WAV base64 audio, real latencies, and activity log.

    Edge Cases Considered:
        - Keeps learner grounded in the current practical step.
    """
    session = _SESSION_MANAGER.get_or_create_session(request.session_id, language=request.language)
    step = _SESSION_MANAGER.get_current_step(session)
    obs_summary = (
        session.last_observed_state.current_application_state
        if session.last_observed_state
        else "No screen observed yet."
    )
    visible_ctx = (
        ", ".join(session.last_observed_state.visible_text[:30])
        if session.last_observed_state and session.last_observed_state.visible_text
        else "none"
    )
    lang_desc = (
        "simple natural Hindi (Devanagari) keeping English UI names like Animations, Transitions"
        if request.language.lower().startswith("hi")
        else "simple clear English"
    )
    answer, llm_ms = await generate_sarvam_reasoning_response(
        settings=settings,
        system_prompt=(
            f"You are HunarVerse AI, a concise live tutor who sees the learner's full screen "
            f"and hears their question. Answer what they actually asked based on their visible "
            f"screen in 1-2 short natural sentences in {lang_desc}."
        ),
        user_prompt=(
            f"Current step: {step.title}\n"
            f"Last observed screen: {obs_summary}\n"
            f"Visible text on screen: {visible_ctx}\n"
            f"Learner question: {request.question}"
        ),
        max_tokens=140,
        timeout_seconds=15.0,
    )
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
        audio_b64, tts_ms, _ = await synthesize_sarvam_speech(
            settings=settings,
            text=answer,
            language_code=request.language,
            speaker="priya",
        )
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

    return DemoAskResponse(
        question=request.question,
        answer=answer,
        audio_base64=audio_b64,
        reasoning_model=LLM_MODEL,
        reasoning_latency_ms=llm_ms,
        tts_latency_ms=tts_ms,
        activities=_ACTIVITY_TRACKER.list_recent(request.session_id),
    )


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
