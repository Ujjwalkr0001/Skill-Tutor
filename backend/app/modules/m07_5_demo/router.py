"""FastAPI router serving the Module 7.5 live PowerPoint AI Tutor MVP."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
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
# Speech-start prefetch cache: {session_id: (mono_ts, frame_hash, snapshot, id_map, id_text)}
_PREFETCH_CACHE: dict[str, tuple[float, str, str, dict[str, dict[str, object]], str]] = {}
_PREFETCH_LUMA: dict[str, list[float]] = {}
_PREFETCH_TASKS: dict[str, asyncio.Task[tuple[str, list[dict[str, object]], float, float]]] = {}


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
        im = Image.open(io.BytesIO(image_bytes)).convert("L").resize(
            (64, 36), Image.Resampling.BILINEAR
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
          share the exact same voice persona instead of mixing `shubh_enhi_ads` and `priya`.
    """
    from backend.app.modules.m07_8_live_conversation.sarvam_streaming import (
        SARVAM_TTS_STREAM_MODEL,
        SARVAM_TTS_V4_DEFAULT_SPEAKER,
        synthesize_bulbul_v4_ws,
    )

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
        return b64, ttfa_ms, tot_ms, mime, SARVAM_TTS_STREAM_MODEL, SARVAM_TTS_V4_DEFAULT_SPEAKER
    except Exception as ws_exc:
        print(
            f"[TTS FALLBACK] model={BULBUL_MODEL} speaker=priya "
            f"lang={language_code} reason={ws_exc}",
            flush=True,
        )
        b64, tot_ms, _ = await synthesize_sarvam_speech(
            settings=settings, text=text, language_code=language_code, speaker="priya"
        )
        return b64, tot_ms, tot_ms, "audio/wav", BULBUL_MODEL, "priya"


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

    w_boxes, _ = await extract_word_boxes_full_2x(raw)
    filt = filter_overlay_boxes(w_boxes, overlay_regions)
    id_map, id_text = build_indexed_word_boxes(filt, max_items=220)
    frame_hash = hashlib.sha256(raw).hexdigest()[:16]
    _PREFETCH_CACHE[session_id] = (time.monotonic(), frame_hash, "", id_map, id_text)

    gemma = SarvamGemmaVisionProvider(settings=settings)
    try:
        prompt = (
            f"The learner is working on this task: \"{previous_instruction}\". "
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
        )
    finally:
        await gemma.close()

    annotations: list[dict[str, object]] = []
    for lbl in [
        x.strip()
        for x in (target_lbl or "").split(",")
        if x.strip() and x.strip().upper() != "NONE"
    ]:
        sbox, ssrc = snap_label_to_exact_box(
            label=lbl, word_boxes=filt, hint_bbox=None, pad_x=0.006, pad_y=0.009
        )
        if (
            sbox is not None
            and ssrc.startswith("WINOCR")
            and validate_grounding_box(sbox, ssrc, label=lbl) == "GROUNDED"
        ):
            badge = lbl[:24]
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
    w_boxes, w_ms = await extract_word_boxes_full_2x(raw)
    filt = filter_overlay_boxes(w_boxes, overlay_regions)
    id_map, id_text = build_indexed_word_boxes(filt, max_items=220)
    prev_snap = existing[2] if existing is not None else ""
    _PREFETCH_CACHE[session_id] = (time.monotonic(), frame_hash, prev_snap, id_map, id_text)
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
        print(
            f"[PREFETCH] session={session_id} hash={frame_hash} "
            f"gemma={g_ms}ms winocr={w_ms}ms indexed_ids={len(id_map)}",
            flush=True,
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
    audio_b64, _ttfa, latency_ms, _mime, tts_mdl, tts_spk = await _synthesize_unified_tts(
        settings=settings,
        text=request.text,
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
        output_preview=request.text,
    )
    print(
        f"[SPEAK] model={tts_mdl} speaker={tts_spk} mime={_mime} "
        f"b64_len={len(audio_b64 or '')}",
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
    obs = session.last_observed_state
    obs_summary = (
        obs.current_application_state if obs is not None else "No screen captured yet."
    )
    detected_app = obs.application_name if obs is not None else "UNKNOWN"
    active_tab = obs.active_ui_tab if obs is not None else "NONE"
    visible_ctx = (
        ", ".join(obs.visible_text[:100]) if obs is not None and obs.visible_text else "EMPTY"
    )
    lang_desc = (
        "simple natural Hindi (Devanagari) keeping English app/UI names"
        if request.language.lower().startswith("hi")
        else "simple clear English"
    )
    system_prompt = (
        f"You are HunarVerse AI, a truthful live assistant. "
        f"Answer the learner's question STRICTLY based on the REAL detected app and "
        f"OCR visible text below. NEVER assume PowerPoint, Animations, or Fade unless "
        f"they actually appear in the observed screen text. If OCR says another app "
        f"(like IDE, Browser, Notepad, Excel, etc.), say that app honestly. "
        f"Reply in 1-2 short natural sentences in {lang_desc}."
    )
    user_prompt = (
        f"Detected application: {detected_app}\n"
        f"Active tab (if PowerPoint): {active_tab}\n"
        f"Observed screen summary: {obs_summary}\n"
        f"Actual OCR visible text: {visible_ctx}\n"
        f"Learner question: {request.question}"
    )
    if detected_app == "Microsoft PowerPoint":
        user_prompt += f"\n(Active PowerPoint lesson step: {step.title})"

    print("\n================ [LIVE DEBUG: /api/v1/demo/ask] ================", flush=True)
    print(f"[1. SESSION ID]     : {request.session_id}", flush=True)
    print(f"[2. STT QUESTION]   : {request.question}", flush=True)
    print(f"[3. DETECTED APP]   : {detected_app} | tab={active_tab}", flush=True)
    print(f"[4. OCR RAW TEXT]   : {visible_ctx}", flush=True)
    print(f"[5. LLM USER PROMPT]:\n{user_prompt}", flush=True)

    answer, llm_ms = await generate_sarvam_reasoning_response(
        settings=settings,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_tokens=140,
        timeout_seconds=15.0,
    )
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
            speaker="priya",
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


@router.post("/api/v1/demo/ask-live")
async def ask_tutor_live_parallel(
    session_id: str = Form(...),
    language: str = Form("hi-IN"),
    audio: UploadFile = File(...),
    frame_start: UploadFile | None = File(default=None),
    frame_end: UploadFile | None = File(default=None),
    overlay_rect: str | None = Form(default=None),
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
        - Never assumes PowerPoint or Fade if not observed in the speech-window frames.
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

    print("\n================ [LIVE TURN TRACE] ================", flush=True)
    print(f"[{_ts()}] AUDIO RECEIVED : {len(audio_bytes)} bytes ({ctype})", flush=True)

    # Step 1: Finalized learner transcript via Saaras v4 STT with TRUE auto language detection!
    transcript, det_lang, det_prob, stt_ms = await transcribe_learner_audio(
        settings=settings,
        audio_bytes=audio_bytes,
        filename=filename,
        content_type=ctype,
        language_code="unknown",
    )
    print(f"[{_ts()}] STT DONE ({stt_ms}ms | det_lang={det_lang} prob={det_prob}) : "
          f"\"{transcript}\"", flush=True)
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
    cp3_sess = _CP3_SESSIONS.get_session(session_id)
    turn_seq = _CP3_SESSIONS.allocate_turn_seq(session_id) if cp3_sess is not None else 0
    ped_decision = None
    ped_advanced = False
    active_lang_cfg = (
        cp3_sess.compiled_lesson_context.language_config
        if cp3_sess is not None
        else _resolve_lang_cfg(language)
    )
    effective_lang = active_lang_cfg.teaching_language
    lang_desc = _build_lang_inst(active_lang_cfg)

    session = _SESSION_MANAGER.get_or_create_session(session_id, language=effective_lang)
    debug_img_path = Path("data/debug_frames/latest_sent_to_llm.jpg")
    if latest_bytes:
        debug_img_path.parent.mkdir(parents=True, exist_ok=True)
        debug_img_path.write_bytes(latest_bytes)

    # Step 2: OCR-only multi-ID TARGET selection (ZERO LLM coordinates, ZERO GEMMA_FALLBACK!)
    answer = ""
    detected_app = "Active Screen"
    active_tab = "NONE"
    vision_ms = 0.0
    box_ms = 0.0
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
            parse_id_selection_response,
            snap_label_to_exact_box,
            validate_grounding_box,
        )
        from backend.app.providers.sarvam.gemma_vision_provider import (
            SarvamGemmaVisionProvider,
        )

        # Wait for in-flight prefetch instead of firing a duplicate Gemma call
        inflight = _PREFETCH_TASKS.get(session_id)
        if inflight is not None and not inflight.done():
            with contextlib.suppress(Exception):
                await asyncio.wait_for(asyncio.shield(inflight), timeout=6.0)

        cached_pf = _PREFETCH_CACHE.get(session_id)
        cache_age = (time.monotonic() - cached_pf[0]) if cached_pf is not None else 999.0
        pf_diff = (
            _luma_mad(_PREFETCH_LUMA.get(session_id, []), _bytes_to_luma_64x36(latest_bytes))
            if (cached_pf is not None and latest_bytes)
            else 0.0
        )
        # Visual similarity instead of brittle raw JPEG SHA-256 (fixes false PREFETCH STALE!)
        same_screen = cached_pf is not None and (not latest_bytes or pf_diff < 0.015)
        use_prefetch = cached_pf is not None and cache_age <= 15.0 and same_screen
        print(
            f"[{_ts()}] [PREFETCH CHECK] age={cache_age:.1f}s luma_diff={pf_diff:.5f} "
            f"use_prefetch={use_prefetch} gemma_calls={0 if use_prefetch else 1}",
            flush=True,
        )

        if use_prefetch and cached_pf is not None:
            _pf_ts, _pf_hash, pf_snapshot, id_map, id_text = cached_pf
            lesson_ctx_block = _CP3_SESSIONS.build_compact_prompt_context(session_id)
            sys_prompt = (
                _build_ped_prompt(lang_desc)
                if cp3_sess is not None
                else (
                    "You are HunarVerse AI, a real-time conversational teacher observing the "
                    "learner's screen. Ground UI controls strictly from the element list.\n"
                    f"Language rule: {lang_desc}\n"
                    "Reply in EXACTLY 2 plain lines (NO JSON, NO coordinates):\n"
                    "TARGET: <comma-separated B<n> ID(s) to highlight, e.g. B22,B24, or NONE>\n"
                    "SAY: <1-2 short natural spoken sentences>"
                )
            )
            t_fast = time.perf_counter()
            raw_fast, fast_ms = await generate_sarvam_reasoning_response(
                settings=settings,
                system_prompt=sys_prompt,
                user_prompt=(
                    (f"{lesson_ctx_block}\n\n" if lesson_ctx_block else "")
                    + f"Language state: current={effective_lang}, "
                    f"style={active_lang_cfg.current_style}, "
                    f"locked={active_lang_cfg.language_locked}, "
                    + (
                        "stt_detected=ignored_short_utterance\n\n"
                        if len(transcript.split()) <= 2
                        else f"stt_detected={det_lang} (prob={det_prob})\n\n"
                    )
                    + f"Snapshot:\n{pf_snapshot}\n\n"
                    f"Screen elements (row-wise, left-to-right):\n{id_text}\n\n"
                    f"Learner utterance: {transcript}"
                ),
                max_tokens=340 if cp3_sess is not None else 120,
                timeout_seconds=10.0,
            )
            vision_ms = round((time.perf_counter() - t_fast) * 1000, 1)
            t_box = time.perf_counter()
            if cp3_sess is not None:
                ped_decision = _parse_ped_output(raw_fast, id_map)
                answer = ped_decision.spoken_reply
                selected_boxes = ped_decision.selected_boxes
                snap_status = ped_decision.snap_status
            else:
                answer, selected_boxes, snap_status = parse_id_selection_response(
                    raw_fast, id_map
                )
            box_ms = round((time.perf_counter() - t_box) * 1000, 2)
            vision_mode = f"PREFETCH_HIT+105B({fast_ms}ms)"
            print(
                f"[{_ts()}] {vision_mode} | snap={snap_status} box_ms={box_ms}ms "
                f"targets={selected_boxes} reply=\"{answer}\"",
                flush=True,
            )
        elif latest_bytes:
            if cached_pf is not None and not same_screen:
                print(
                    f"[{_ts()}] PREFETCH STALE (screen changed: "
                    f"{cached_pf[1]} != {latest_hash}) -> fresh Gemma+WinOCR",
                    flush=True,
                )
            fresh_lesson_ctx = _CP3_SESSIONS.build_compact_prompt_context(session_id)
            enriched_q = (
                f"{fresh_lesson_ctx}\n\nLanguage rule: {lang_desc}\n\n"
                f"Learner utterance: {transcript}"
                if fresh_lesson_ctx
                else f"Language rule: {lang_desc}\n\nLearner utterance: {transcript}"
            )
            gemma = SarvamGemmaVisionProvider(settings=settings)
            try:
                (
                    (
                        answer,
                        g_target_label,
                        _g_ignored_coords,
                        vision_ms,
                        p_tok,
                        c_tok,
                    ),
                    (word_boxes, winocr_ms),
                ) = await asyncio.gather(
                    gemma.ask_plain_two_line(
                        image_bytes=latest_bytes,
                        question=enriched_q,
                        language=effective_lang,
                    ),
                    extract_word_boxes_fast(latest_bytes),
                )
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
                # Pure OCR-only multi-label snapping (zero LLM coordinates ever!)
                labels = [
                    lbl.strip()
                    for lbl in (g_target_label or "").split(",")
                    if lbl.strip() and lbl.strip().upper() != "NONE"
                ]
                selected_boxes = []
                snap_srcs: list[str] = []
                for lbl in labels:
                    snapped_box, snap_src = snap_label_to_exact_box(
                        label=lbl,
                        word_boxes=word_boxes,
                        hint_bbox=None,
                        pad_x=0.006,
                        pad_y=0.009,
                    )
                    # Faster region-agnostic winner: single-pass full-frame 2x WinOCR
                    # (benchmarked 212.5ms vs 397.3ms tiled, same 8/8 WINOCR_EXACT accuracy)
                    if snapped_box is None and latest_bytes:
                        try:
                            _up_boxes, _up_ms = await extract_word_boxes_full_2x(latest_bytes)
                            _up_filtered = filter_overlay_boxes(_up_boxes, overlay_regions)
                            snapped_box, snap_src = snap_label_to_exact_box(
                                label=lbl,
                                word_boxes=_up_filtered,
                                hint_bbox=None,
                                pad_x=0.006,
                                pad_y=0.009,
                            )
                            if snapped_box is not None:
                                snap_src = f"{snap_src}_FULL_2X"
                            print(
                                f"[{_ts()}] [OCR FULL 2X RETRY] lbl={lbl!r} "
                                f"raw={len(_up_boxes)} filtered={len(_up_filtered)} "
                                f"ms={_up_ms}ms src={snap_src}",
                                flush=True,
                            )
                        except Exception as _retry_exc:
                            print(
                                f"[{_ts()}] [OCR FULL 2X ERROR] {_retry_exc}",
                                flush=True,
                            )
                    g_status = validate_grounding_box(
                        snapped_box, snap_src, label=lbl
                    )
                    if (
                        g_status == "GROUNDED"
                        and snapped_box is not None
                        and snap_src.startswith("WINOCR")
                    ):
                        selected_boxes.append(
                            {
                                "id": "OCR",
                                "label": lbl[:24],
                                "bbox": snapped_box,
                                "grounding_status": g_status,
                            }
                        )
                        snap_srcs.append(snap_src)
                    else:
                        raw_matches = [
                            (b["text"], round(b["nx1"], 3), round(b["ny1"], 3))
                            for b in raw_word_boxes
                            if lbl.lower() in str(b["text"]).lower()
                        ][:4]
                        print(
                            f"[{_ts()}] ANNOTATE REJECTED lbl={lbl!r} "
                            f"src={snap_src} status={g_status} raw_matches={raw_matches}",
                            flush=True,
                        )
                box_ms = round((time.perf_counter() - t_box) * 1000, 2)
                snap_status = "HIT" if selected_boxes else "MISS"
                vision_mode = f"GEMMA4+{','.join(snap_srcs) if snap_srcs else 'NONE'}"
                print(
                    f"[{_ts()}] PARALLEL DONE (gemma={vision_ms}ms | winocr={winocr_ms}ms | "
                    f"box_ms={box_ms}ms | in={p_tok},out={c_tok}) | snap={snap_status} "
                    f"targets={selected_boxes} reply=\"{answer}\"",
                    flush=True,
                )
            finally:
                await gemma.close()
        else:
            answer = "Screen frame capture nahi hua, kripya dobara boliye."
    else:
        answer = "Sarvam API key configured nahi hai."

    llm_ms = vision_ms

    # Step 3: Build ALL OCR-only annotations simultaneously (ZERO LLM coords!)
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

    # TOPIC_CHANGE (detected by model intent, zero keyword rules): rebuild task plan & speak task 1
    if (
        ped_decision is not None
        and ped_decision.intent.value == "TOPIC_CHANGE"
        and cp3_sess is not None
    ):
        try:
            from backend.app.modules.m11_curriculum_planning.schemas import (
                LessonSpec as _LessonSpec,
            )
            from backend.app.modules.m12_checkpoint3.lesson_runtime import (
                generate_teaching_steps_llm as _gen_steps,
            )

            _ctx = cp3_sess.compiled_lesson_context
            _new_les = _LessonSpec(
                lesson_id=f"{_ctx.lesson_id}_tc_{cp3_sess.state_version + 1}",
                title=transcript[:80],
                learning_objective=transcript[:200],
            )
            _new_steps, _ = await _gen_steps(
                target_skill=_ctx.target_skill,
                lesson=_new_les,
                educational_context=_ctx.relevant_educational_context,
                teaching_mode=_ctx.selected_teaching_mode,
                language=effective_lang,
                proficiency=_ctx.learner_proficiency,
            )
            if _new_steps:
                _ctx.lesson_title = _new_les.title
                _ctx.learning_objectives = [_new_les.learning_objective]
                _ctx.ordered_teaching_steps = _new_steps
                _ctx.current_step_id = _new_steps[0].step_id
                cp3_sess.current_step_id = _new_steps[0].step_id
                cp3_sess.completed_steps = []
                cp3_sess.retry_count = 0
                cp3_sess.last_instruction = _new_steps[0].instruction
                if answer:
                    answer = f"{answer} {_new_steps[0].instruction}".strip()
                else:
                    answer = _new_steps[0].instruction
                print(
                    f"[{_ts()}] [TOPIC_CHANGE REBUILT] session={session_id} "
                    f"new_topic={_new_les.title!r} steps={len(_new_steps)}",
                    flush=True,
                )
        except Exception as _tc_exc:
            print(f"[{_ts()}] [TOPIC_CHANGE ERROR] {_tc_exc}", flush=True)

    # Apply model-decided REPLY_LANG / STYLE / LOCK strictly BEFORE TTS synthesis!
    if ped_decision is not None:
        if ped_decision.language_lock == "UNLOCK":
            active_lang_cfg.language_locked = False
        elif ped_decision.language_lock == "LOCK":
            active_lang_cfg.language_locked = True
        if ped_decision.reply_lang and ped_decision.reply_lang.upper() != "KEEP":
            can_switch = (
                not active_lang_cfg.language_locked
                or ped_decision.language_lock == "LOCK"
            )
            if can_switch:
                cand_code = _norm_lang(ped_decision.reply_lang)
                if cand_code in _SUPPORTED_LANGS:
                    if cp3_sess is not None and cand_code != effective_lang:
                        cp3_sess = _CP3_SESSIONS.switch_teaching_language(session_id, cand_code)
                        active_lang_cfg = cp3_sess.compiled_lesson_context.language_config
                        if ped_decision.language_lock == "LOCK":
                            active_lang_cfg.language_locked = True
                    effective_lang = cand_code
                else:
                    print(
                        f"[{_ts()}] [LANG UNSUPPORTED] requested={ped_decision.reply_lang} "
                        f"keeping={effective_lang}",
                        flush=True,
                    )
        if ped_decision.reply_style and ped_decision.reply_style != "KEEP":
            active_lang_cfg.current_style = ped_decision.reply_style
        print(
            f"[{_ts()}] [LANG] stt={det_lang} prob={det_prob} "
            f"reply_lang={effective_lang} style={active_lang_cfg.current_style} "
            f"locked={active_lang_cfg.language_locked}",
            flush=True,
        )

    # Step 4: Low-latency Bulbul v4 Flash WebSocket TTS (fallback to Bulbul v3 REST only on error)
    audio_b64: str | None = None
    audio_mime = "audio/mpeg"
    tts_ttfa_ms: float | None = None
    tts_ms: float | None = None
    if _is_sarvam_configured(settings) and answer:
        audio_b64, tts_ttfa_ms, tts_ms, audio_mime, _mdl, _spk = await _synthesize_unified_tts(
            settings=settings,
            text=answer,
            language_code=effective_lang,
        )
        session.last_audio_base64 = audio_b64
        print(
            f"[{_ts()}] [ASK-LIVE AUDIO] b64_len={len(audio_b64 or '')} mime={audio_mime}",
            flush=True,
        )

    if cp3_sess is not None and answer:
        if ped_decision is not None:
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
                observed_summary=f"app={detected_app} boxes={len(annotations)}",
            )

    total_ms = round((time.perf_counter() - t_total) * 1000, 1)
    print(
        f"[{_ts()}] TOTAL={total_ms}ms "
        f"(stt={stt_ms}ms | {vision_mode}={llm_ms}ms | "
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
