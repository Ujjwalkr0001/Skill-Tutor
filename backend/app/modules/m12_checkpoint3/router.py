"""FastAPI router uniting M10, M11, M11.2 (yt-dlp/FFmpeg), M11.3 (Sarvam/pgvector/Neo4j), and UI."""

from __future__ import annotations

import os
import re
import secrets
import time
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

# Repo root & `.env` path; loaded lazily inside `prepare_autonomous_learning()`
# so importing this router in unit tests never pollutes `os.environ`.
_REPO_ROOT = Path(__file__).resolve().parents[4]
_ENV_FILE = _REPO_ROOT / ".env"

from backend.app.modules.m10_resource_discovery.config import load_discovery_config  # noqa: E402
from backend.app.modules.m10_resource_discovery.service import (  # noqa: E402
    ResourceDiscoveryService,
)
from backend.app.modules.m11_2_multimodal_integration.config import (  # noqa: E402
    MultimodalIntegrationConfig,
)
from backend.app.modules.m11_2_multimodal_integration.integration_service import (  # noqa: E402
    MultimodalResourceIntegrationService,
)
from backend.app.modules.m11_2_multimodal_integration.video_acquisition import (  # noqa: E402
    acquire_and_extract_educational_video,
)
from backend.app.modules.m11_3_semantic_persistence.config import (  # noqa: E402
    load_module_11_3_config,
)
from backend.app.modules.m11_3_semantic_persistence.semantic_graph_expander import (  # noqa: E402
    expand_procedural_graph_bounded,
)
from backend.app.modules.m11_curriculum_planning.config import (  # noqa: E402
    load_curriculum_planning_config,
)
from backend.app.modules.m11_curriculum_planning.service import (  # noqa: E402
    CurriculumPlanningService,
)
from backend.app.modules.m12_checkpoint3.lesson_runtime import (  # noqa: E402
    SESSION_MANAGER,
    ConnectionStage,
    TeachingState,
    compile_lesson_context,
)
from backend.app.modules.m12_checkpoint3.prep_cache import (  # noqa: E402
    SkillPrepCache,
    compute_goal_key,
)

router = APIRouter(tags=["Checkpoint 3 - Unified Autonomous Platform"])

_HTML_PATH = Path(__file__).with_name("checkpoint3.html")
_BROWSER_TUTOR_JS = Path(__file__).with_name("browser_screen_tutor.js")
_BROWSER_TUTOR_CSS = Path(__file__).with_name("browser_screen_tutor.css")
_VIDEO_CACHE = _REPO_ROOT / "data" / "video_cache"
_PREP_CACHE_DIR = _REPO_ROOT / "data" / "cp3_cache"
_PREP_CACHE = SkillPrepCache(_PREP_CACHE_DIR)


class PrepareLearningRequest(BaseModel):
    """Natural-language universal skill learning input from Screen 1."""

    raw_goal: str
    preferred_language: str = "hi"
    proficiency_level: str = "beginner"
    learner_id: str = "cp3_demo_learner"
    acquire_video: bool = True
    force_refresh: bool = False


def _build_teaching_mode_payload(
    modality: str,
    acquired_count: int = 0,
    ku_count: int = 0,
    classification_source: str = "llm",
) -> dict[str, Any]:
    """Build teaching mode descriptor from normalized modality (`SCREEN`/`CAMERA`/`VOICE`/`UNSURE`)."""
    has_evidence = acquired_count > 0 or ku_count > 0
    norm = (modality or "").strip().upper()
    if norm == "SCREEN":
        return {
            "mode": "SCREEN_INTERACTIVE",
            "button_label": "Start Screen Learning",
            "launch_url": None,
            "launch_endpoint": None,
            "capture_sources": ["Browser Screen Share", "Microphone"],
            "capabilities": [
                "Browser Screen Capture",
                "Server-side RapidOCR",
                "Live Step Verification",
                "Saaras v4",
                "Bulbul voice guidance",
            ],
            "readiness": (
                "READY_FOR_VERIFIED_TEACHING" if has_evidence else "INSUFFICIENT_EVIDENCE"
            ),
            "reason": "Software/screen-based skill; browser screen sharing and voice guidance selected.",
            "classification_source": classification_source,
        }
    if norm == "VOICE":
        return {
            "mode": "AUDIO_INTERACTIVE",
            "button_label": "Start Voice Learning",
            "launch_url": "/api/v1/amve/camera-test",
            "launch_endpoint": None,
            "capture_sources": ["Microphone"],
            "capabilities": ["Saaras v4 STT", "Sarvam LLM", "Bulbul v4 Flash WS TTS"],
            "readiness": "GUIDANCE_ONLY" if has_evidence else "INSUFFICIENT_EVIDENCE",
            "reason": "Spoken or audio skill; conversational voice guidance selected.",
            "classification_source": classification_source,
        }
    if norm == "CAMERA":
        return {
            "mode": "CAMERA_INTERACTIVE",
            "button_label": "Start Camera Learning",
            "launch_url": "/api/v1/amve/camera-test",
            "launch_endpoint": None,
            "capture_sources": ["Live Camera", "Microphone"],
            "capabilities": [
                "OpenCV AMVE Verification",
                "Gemma 4 On-Demand",
                "SVG Camera Overlay",
                "Saaras v4",
                "Bulbul v4 WS",
            ],
            "readiness": "PARTIALLY_VERIFIABLE" if has_evidence else "INSUFFICIENT_EVIDENCE",
            "reason": "Physical or visual skill; live camera overlay and voice guidance selected.",
            "classification_source": classification_source,
        }
    return {
        "mode": "ASK_LEARNER",
        "button_label": "Choose how to learn",
        "launch_url": None,
        "launch_endpoint": None,
        "capture_sources": [],
        "capabilities": ["Screen share", "Camera", "Voice"],
        "readiness": "NEEDS_MODE_CHOICE",
        "reason": "Not sure whether this skill is best learned with screen share, camera, or voice. Please choose.",
        "classification_source": classification_source,
    }


async def _select_teaching_mode(
    raw_goal: str,
    target_skill: str,
    acquired_count: int = 0,
    ku_count: int = 0,
) -> dict[str, Any]:
    """
    Classify the best teaching modality (`SCREEN`, `CAMERA`, `VOICE`, or `UNSURE`)
    using the configured Sarvam reasoning LLM (temperature 0, zero hardcoded app names).
    """
    if not os.getenv("SARVAM_API_KEY", "").strip():
        return _build_teaching_mode_payload(
            "UNSURE", acquired_count, ku_count, classification_source="fallback_unsure"
        )
    try:
        from backend.app.core.config import get_settings
        from backend.app.modules.m07_5_demo.sarvam_adapters import (
            generate_sarvam_reasoning_response,
        )

        settings = get_settings()
        raw, _ms = await generate_sarvam_reasoning_response(
            settings=settings,
            system_prompt=(
                "Classify how a learner should best be guided live for this skill. "
                "Respond with EXACTLY ONE word:\n"
                "- SCREEN: done on a computer, browser, web app, or software interface.\n"
                "- CAMERA: physical, hands-on, paper, craft, or real-world visual activity.\n"
                "- VOICE: spoken language, conversation, pronunciation, or listening-only skill.\n"
                "- UNSURE: ambiguous or could equally fit multiple modes.\n"
                "Respond with ONLY SCREEN, CAMERA, VOICE, or UNSURE."
            ),
            user_prompt=f"Goal: {raw_goal}\nSkill: {target_skill}",
            max_tokens=8,
            timeout_seconds=8.0,
            temperature=0.0,
        )
        token = (raw or "").strip().upper().strip(".\"'`")
        if token in {"SCREEN", "CAMERA", "VOICE", "UNSURE"}:
            return _build_teaching_mode_payload(
                token, acquired_count, ku_count, classification_source="llm"
            )
    except Exception:
        pass
    return _build_teaching_mode_payload(
        "UNSURE", acquired_count, ku_count, classification_source="fallback_unsure"
    )


@router.get("/checkpoint3", response_class=HTMLResponse)
async def serve_checkpoint3_ui() -> HTMLResponse:
    """
    Input:
        None.

    Processing:
        1. Serve the single-page 8-screen Checkpoint 3 web application.

    Output:
        HTMLResponse: Self-contained HTML/CSS/JS frontend.

    Edge Cases Considered:
        - Returns HTTP 404 cleanly if the template file is missing.
    """
    if not _HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="checkpoint3.html not found")
    return HTMLResponse(_HTML_PATH.read_text(encoding="utf-8"))


@router.get("/checkpoint3/browser-screen-tutor.js")
async def serve_browser_screen_tutor() -> FileResponse:
    """Serve the browser screen-share client on the same origin as the dashboard."""
    if not _BROWSER_TUTOR_JS.exists():
        raise HTTPException(status_code=404, detail="browser screen tutor script not found")
    return FileResponse(_BROWSER_TUTOR_JS, media_type="application/javascript")


@router.get("/checkpoint3/browser-screen-tutor.css")
async def serve_browser_screen_tutor_styles() -> FileResponse:
    """Serve the floating tutor's scoped styles to the page and its picture-in-picture window."""
    if not _BROWSER_TUTOR_CSS.exists():
        raise HTTPException(status_code=404, detail="browser screen tutor styles not found")
    return FileResponse(_BROWSER_TUTOR_CSS, media_type="text/css")


@router.get("/api/v1/cp3/frame/{video_id}/{filename}")
async def serve_extracted_frame(video_id: str, filename: str) -> FileResponse:
    """
    Input:
        video_id (str): Cached video directory identifier.
        filename (str): Extracted JPEG filename (`frame_001.jpg`, etc.).

    Processing:
        1. Resolve path strictly within `data/video_cache/<video_id>/frames/` (traversal guard).

    Output:
        FileResponse: Real extracted FFmpeg JPEG frame.

    Edge Cases Considered:
        - Blocks path traversal attempts cleanly with HTTP 400/404.
    """
    if "/" in video_id or "\\" in video_id or ".." in video_id:
        raise HTTPException(status_code=400, detail="Invalid video_id.")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    fp = (_VIDEO_CACHE / video_id / "frames" / filename).resolve()
    if not str(fp).startswith(str(_VIDEO_CACHE.resolve())) or not fp.exists():
        raise HTTPException(status_code=404, detail="Frame not found.")
    return FileResponse(fp, media_type="image/jpeg")


class StartLessonRequest(BaseModel):
    """Explicit lesson selection payload from the Checkpoint 3 dashboard."""

    curriculum_id: str
    lesson_id: str
    learner_id: str = "cp3_demo_learner"
    preferred_language: str = "hi"
    proficiency_level: str = "beginner"
    teaching_mode: str = "SCREEN_INTERACTIVE"
    current_screen_context: str = ""


class LaunchElectronRequest(BaseModel):
    """Optional session identifier bound to the Electron companion via process env."""

    session_id: str | None = None


class BindSessionRequest(BaseModel):
    """Companion handshake binding request."""

    binding_token: str | None = None
    companion_kind: str = "electron"


class SessionActionRequest(BaseModel):
    """Explicit learner control action routed through the TeachingSessionManager."""

    action: str  # done | check | repeat | help | next | pause | resume | stop
    feedback: str | None = None


@router.post("/api/v1/cp3/launch-electron")
async def launch_electron_companion(
    body: LaunchElectronRequest | None = None,
) -> dict[str, Any]:
    """A hosted API cannot launch a desktop app on the requesting device."""
    raise HTTPException(
        status_code=409,
        detail="Use /checkpoint3 for browser screen learning. A hosted API cannot launch a native app on the learner's device.",
    )


def _session_snapshot(session_id: str) -> dict[str, Any]:
    """
    Input:
        session_id (str): Active teaching session ID.

    Processing:
        1. Build a compact, non-secret snapshot from the authoritative `SESSION_MANAGER`.

    Output:
        dict[str, Any]: Unified progress payload shared by frontend, Electron, and camera.

    Edge Cases Considered:
        - Never exposes `binding_token` in public status snapshots.
    """
    sess = SESSION_MANAGER.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Teaching session '{session_id}' not found.")
    ctx = sess.compiled_lesson_context
    cur = SESSION_MANAGER.get_current_step(session_id)
    return {
        "session_id": sess.session_id,
        "learner_id": sess.learner_id,
        "curriculum_id": sess.curriculum_id,
        "curriculum_version": sess.curriculum_version,
        "module_id": ctx.module_id,
        "module_index": ctx.module_index,
        "module_title": ctx.module_title,
        "lesson_id": ctx.lesson_id,
        "lesson_index": ctx.lesson_index,
        "lesson_title": ctx.lesson_title,
        "target_skill": ctx.target_skill,
        "practical_task_id": sess.current_practical_task_id,
        "current_step_id": cur.step_id,
        "current_step_index": cur.step_index,
        "total_steps": len(ctx.ordered_teaching_steps),
        "step_objective": cur.objective,
        "learner_speech": sess.learner_speech or sess.last_instruction or cur.instruction,
        # Backward-compatible alias; it contains learner-facing speech only.
        "current_instruction": sess.learner_speech or sess.last_instruction or cur.instruction,
        "expected_outcome": cur.expected_post_state,
        "completed_steps": sess.completed_steps,
        "retry_count": sess.retry_count,
        "teaching_state": sess.current_teaching_state.value,
        "state_version": sess.state_version,
        "pedagogical_action": sess.last_pedagogical_action,
        "learner_intent": sess.last_learner_intent,
        "decision_rationale": sess.last_decision_rationale,
        "competency_assessments": {
            k: v.model_dump(mode="json") for k, v in sess.competency_assessments.items()
        },
        "connection_stage": sess.connection_stage.value,
        "context_acknowledged": sess.context_acknowledged,
        "session_status": sess.session_status,
        "teaching_mode": ctx.selected_teaching_mode,
        "language": ctx.language_config.teaching_language,
        "language_config": ctx.language_config.model_dump(mode="json"),
        "readiness": {
            "curriculum_readiness": ctx.curriculum_readiness,
            "lesson_context_readiness": ctx.lesson_context_readiness,
            "tutor_activation_readiness": ctx.tutor_activation_readiness,
            "verification_readiness": ctx.verification_readiness,
        },
        "reference_artifact_ids": ctx.reference_artifact_ids,
        "verification_limitations": ctx.verification_limitations,
    }


@router.post("/api/v1/cp3/lessons/start")
async def start_selected_lesson(req: StartLessonRequest) -> dict[str, Any]:
    """
    Input:
        req (StartLessonRequest):
            Selected curriculum/lesson IDs, learner ownership ID, language, and mode.

    Processing:
        1. Resolve curriculum and validate learner ownership via `SESSION_MANAGER`.
        2. Compile full `CompiledLessonContext` with dynamic LLM-generated teaching steps.
        3. Create authoritative `TeachingSession` with opaque ID and short-lived token.

    Output:
        dict[str, Any]: Session snapshot + compiled lesson context (no secret credentials).

    Edge Cases Considered:
        - Returns HTTP 404 when curriculum/lesson is missing, HTTP 403 on ownership mismatch.
    """
    if _ENV_FILE.exists():
        load_dotenv(_ENV_FILE, override=False)
    try:
        plan = SESSION_MANAGER.get_curriculum(req.curriculum_id, req.learner_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    try:
        ctx = await compile_lesson_context(
            plan=plan,
            lesson_id=req.lesson_id,
            teaching_mode=req.teaching_mode,
            preferred_language=req.preferred_language,
            proficiency=req.proficiency_level,
            current_screen_context=req.current_screen_context,
            graph_node_ids=SESSION_MANAGER.get_graph_nodes(plan.curriculum_id),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        print(
            f"[LESSON START 503] curriculum={req.curriculum_id} lesson={req.lesson_id} error={exc}",
            flush=True,
        )
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    sess = SESSION_MANAGER.create_session(ctx)
    print(
        f"[SESSION CREATED] session_id={sess.session_id} curriculum_id={sess.curriculum_id} "
        f"lesson_id={sess.selected_lesson_id} step_id={sess.current_step_id} "
        f"steps={len(ctx.ordered_teaching_steps)} mode={ctx.selected_teaching_mode}",
        flush=True,
    )
    return {
        "session": _session_snapshot(sess.session_id),
        "lesson_context": ctx.model_dump(mode="json"),
        "desktop_binding": (
            {"session_id": sess.session_id, "binding_token": sess.binding_token}
            if ctx.selected_teaching_mode == "SCREEN_INTERACTIVE"
            else None
        ),
        "launch_endpoint": None,
        "launch_url": (
            f"/api/v1/amve/camera-test?session_id={sess.session_id}"
            if ctx.selected_teaching_mode != "SCREEN_INTERACTIVE"
            else None
        ),
    }


@router.get("/api/v1/cp3/sessions/latest")
async def get_latest_teaching_session() -> dict[str, Any]:
    """
    Input:
        None.

    Processing:
        1. Return the latest active session ID and compact status snapshot for companion
           reconnection (never exposes `binding_token`).

    Output:
        dict[str, Any]: Latest session metadata or `{"active": False}`.

    Edge Cases Considered:
        - Safe when no teaching session has been started yet.
    """
    from backend.app.core.config import get_settings

    if get_settings().environment == "production":
        return {"active": False, "session": None}
    sess = SESSION_MANAGER.get_latest_session()
    if sess is None or sess.session_status in ("STOPPED", "COMPLETED"):
        return {"active": False, "session": None}
    return {"active": True, "session": _session_snapshot(sess.session_id)}


@router.get("/api/v1/cp3/sessions/{session_id}")
async def get_teaching_session(session_id: str) -> dict[str, Any]:
    """
    Input:
        session_id (str): Authoritative teaching session ID.

    Processing:
        1. Return live snapshot from `SESSION_MANAGER`.

    Output:
        dict[str, Any]: Session snapshot.

    Edge Cases Considered:
        - Returns HTTP 404 when session is missing.
    """
    return _session_snapshot(session_id)


@router.post("/api/v1/cp3/sessions/{session_id}/bind")
async def bind_teaching_session(session_id: str, body: BindSessionRequest) -> dict[str, Any]:
    """
    Input:
        session_id (str): Teaching session ID.
        body (BindSessionRequest): Companion kind and optional short-lived binding token.

    Processing:
        1. Validate token (when supplied) and bind companion to authoritative session.
        2. Return compact `CompiledLessonContext` so companion loads lesson state immediately.

    Output:
        dict[str, Any]: Bound snapshot + `lesson_context`.

    Edge Cases Considered:
        - Rejects invalid/expired binding tokens with HTTP 403.
    """
    from backend.app.core.config import get_settings

    if get_settings().environment == "production" and not body.binding_token:
        raise HTTPException(status_code=403, detail="Session binding token required")
    if SESSION_MANAGER.get_session(session_id) is None and body.binding_token:
        from backend.app.core.config import get_settings
        from backend.app.modules.m12_checkpoint3 import live_retrieval
        from backend.app.modules.m12_checkpoint3.session_memory import (
            NeonSessionStore,
            is_durable_memory_enabled,
        )

        if is_durable_memory_enabled():
            store = live_retrieval.session_store(get_settings())
            if store is not None:
                saved = await NeonSessionStore(store).load_session(session_id)
                if saved is not None:
                    if (
                        saved.get("session_id") != session_id
                        or not secrets.compare_digest(body.binding_token, saved["binding_token"])
                        or time.time() > saved["binding_expires_at"]
                    ):
                        raise HTTPException(
                            status_code=403, detail="Invalid or expired session binding"
                        )
                    SESSION_MANAGER.restore_session_from_dict(saved)
    try:
        sess = SESSION_MANAGER.bind_companion(session_id, body.binding_token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if not sess.context_acknowledged:
        sess.connection_stage = ConnectionStage.LESSON_CONTEXT_LOADED
    print(
        f"[COMPANION BOUND] kind={body.companion_kind} session_id={sess.session_id} "
        f"curriculum_id={sess.curriculum_id} lesson_id={sess.selected_lesson_id} "
        f"step_id={sess.current_step_id} stage={sess.connection_stage.value}",
        flush=True,
    )
    return {
        "session": _session_snapshot(sess.session_id),
        "lesson_context": sess.compiled_lesson_context.model_dump(mode="json"),
    }


@router.post("/api/v1/cp3/sessions/{session_id}/ack")
async def acknowledge_lesson_context(session_id: str) -> dict[str, Any]:
    """
    Input:
        session_id (str): Active teaching session ID.

    Processing:
        1. Record explicit companion acknowledgement that lesson context was loaded.
        2. Advance stage to `TEACHING_STARTED` and return the first autonomous instruction.

    Output:
        dict[str, Any]: Updated authoritative session snapshot.

    Edge Cases Considered:
        - Idempotent on reconnect.
    """
    try:
        sess = SESSION_MANAGER.acknowledge_context(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    print(
        f"[CONTEXT ACK] session_id={sess.session_id} curriculum_id={sess.curriculum_id} "
        f"lesson_id={sess.selected_lesson_id} step_id={sess.current_step_id} "
        f"stage={sess.connection_stage.value}",
        flush=True,
    )
    return _session_snapshot(sess.session_id)


class SwitchLanguageRequest(BaseModel):
    """Runtime teaching language switch request preserving lesson progress."""

    teaching_language: str | None = None
    language: str | None = None


@router.post("/api/v1/cp3/sessions/{session_id}/language")
async def switch_session_language(session_id: str, body: SwitchLanguageRequest) -> dict[str, Any]:
    """
    Input:
        session_id (str): Active teaching session ID.
        body (SwitchLanguageRequest): Target teaching language code or name.

    Processing:
        1. Update the session's validated `LanguageConfig` via `SESSION_MANAGER`.
        2. Preserve curriculum, lesson, completed steps, and conversation history.

    Output:
        dict[str, Any]: Updated session snapshot containing the new `language_config`.

    Edge Cases Considered:
        - Returns HTTP 404 when session is missing.
        - Never restarts the course or discards progress.
    """
    target_lang = (body.teaching_language or body.language or "").strip()
    if not target_lang:
        raise HTTPException(status_code=422, detail="teaching_language is required.")
    try:
        sess = SESSION_MANAGER.switch_teaching_language(session_id, target_lang)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    from backend.app.core.config import get_settings
    from backend.app.modules.m12_checkpoint3.curriculum_localizer import localize_session_text

    new_lang = sess.compiled_lesson_context.language_config.teaching_language
    if target_lang.lower() != "auto":
        await localize_session_text(sess, new_lang, get_settings())
    print(
        f"[LANGUAGE SWITCH] session_id={sess.session_id} "
        f"new_lang={new_lang} "
        f"script={sess.compiled_lesson_context.language_config.preferred_script}",
        flush=True,
    )
    return _session_snapshot(sess.session_id)


@router.post("/api/v1/cp3/sessions/{session_id}/annotate-current")
async def annotate_current_step_on_screen(
    session_id: str,
    screenshot: UploadFile = File(...),
    overlay_rect: str | None = Form(default=None),
) -> dict[str, Any]:
    """
    Input:
        session_id (str): Active teaching session ID.
        screenshot (UploadFile): Single screen frame captured when the tutor starts
            speaking a teaching instruction (event-driven, zero background polling).

    Processing:
        1. Run fast native WinOCR word-box extraction (`build_indexed_word_boxes`).
        2. Ask Sarvam 105B text LLM which `B<n>` element ID(s) on screen match the
           current lesson objective / instruction (NO LLM coordinates, NO Gemma call).
        3. Return exact OCR-grounded highlight annotations for the Electron overlay.

    Output:
        dict[str, Any]: `annotations` list, `snap_status`, and measured `winocr_ms`.

    Edge Cases Considered:
        - Returns empty `annotations` cleanly if no matching UI element is visible on screen
          or if WinOCR / Sarvam credentials are unavailable.
    """
    sess = SESSION_MANAGER.get_session(session_id)
    if sess is None:
        return {"annotations": [], "snap_status": "NO_SESSION"}
    raw = await screenshot.read()
    if not raw:
        return {"annotations": [], "snap_status": "EMPTY_FRAME"}

    from backend.app.core.config import get_settings
    from backend.app.modules.m07_5_demo.router import _parse_overlay_regions
    from backend.app.modules.m07_5_demo.sarvam_adapters import (
        generate_sarvam_reasoning_response,
    )
    from backend.app.modules.m07_10_visual_teaching.box_snapper import (
        build_indexed_word_boxes,
        extract_word_boxes_fast,
        filter_overlay_boxes,
        parse_id_selection_response,
        validate_grounding_box,
    )

    settings = get_settings()
    if not settings.sarvam_api_key or not settings.sarvam_api_key.get_secret_value().strip():
        return {"annotations": [], "snap_status": "NO_KEY"}

    word_boxes, winocr_ms = await extract_word_boxes_fast(raw)
    overlay_regions = _parse_overlay_regions(overlay_rect)
    raw_cnt = len(word_boxes)
    word_boxes = filter_overlay_boxes(word_boxes, overlay_regions)
    if overlay_regions:
        print(
            f"[OVERLAY FILTER:step] regions={overlay_regions} "
            f"dropped={raw_cnt - len(word_boxes)} kept={len(word_boxes)}",
            flush=True,
        )
    if not word_boxes:
        return {"annotations": [], "snap_status": "NO_OCR_WORDS", "winocr_ms": winocr_ms}
    id_map, id_text = build_indexed_word_boxes(word_boxes, max_items=220)
    cur = SESSION_MANAGER.get_current_step(session_id)
    raw_resp, llm_ms = await generate_sarvam_reasoning_response(
        settings=settings,
        system_prompt=(
            "You are selecting on-screen UI element ID(s) to highlight while teaching.\n"
            "Given the current teaching instruction and row-wise left-to-right UI elements, "
            "pick ONLY the exact B<n> ID(s) the learner should click or look at right now "
            "(or NONE if the target app/control is not visible on screen).\n"
            "Reply in EXACTLY 2 plain lines:\n"
            "TARGET: <comma-separated B<n> ID(s) or NONE>\n"
            "SAY: ok"
        ),
        user_prompt=(
            f"Skill: {sess.compiled_lesson_context.target_skill}\n"
            f"Instruction: {sess.last_instruction or cur.instruction}\n"
            f"Objective: {cur.objective}\n\n"
            f"Screen elements:\n{id_text}"
        ),
        max_tokens=40,
        timeout_seconds=6.0,
    )
    _say, selected_boxes, snap_status = parse_id_selection_response(raw_resp, id_map)
    annotations: list[dict[str, object]] = []
    for item in selected_boxes:
        bbox = item["bbox"]
        badge = str(item["label"])[:24]
        g_status = validate_grounding_box(bbox, "WINOCR_EXACT", label=badge)
        if g_status != "GROUNDED":
            continue
        annotations.append(
            {
                "annotation_type": "HIGHLIGHT",
                "badge_label": badge,
                "grounding_status": g_status,
                "normalized_box": {
                    "nx1": bbox[0],
                    "ny1": bbox[1],
                    "nx2": bbox[2],
                    "ny2": bbox[3],
                },
                "visual_style": {
                    "stroke": "#38bdf8",
                    "fill": "rgba(56, 189, 248, 0.22)",
                    "strokeWidth": 3,
                    "badgeLabel": badge,
                },
            }
        )
    print(
        f"[STEP ANNOTATE] session_id={session_id} step={cur.step_id} "
        f"winocr={winocr_ms}ms llm={llm_ms}ms snap={snap_status} count={len(annotations)}",
        flush=True,
    )
    return {
        "annotations": annotations,
        "snap_status": snap_status,
        "winocr_ms": winocr_ms,
        "llm_ms": llm_ms,
    }


@router.post("/api/v1/cp3/sessions/{session_id}/action")
async def handle_session_action(session_id: str, body: SessionActionRequest) -> dict[str, Any]:
    """
    Input:
        session_id (str): Active teaching session ID.
        body (SessionActionRequest): Learner action
            (`done|check|repeat|help|next|pause|resume|stop`).

    Processing:
        1. Update `SESSION_MANAGER` as the single source of truth for step progression,
           pause/resume, repeat, retry/help, and completion.

    Output:
        dict[str, Any]: Updated session snapshot.

    Edge Cases Considered:
        - Unknown actions return HTTP 400 cleanly.
    """
    act = body.action.strip().lower()
    sess = SESSION_MANAGER.get_session(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Teaching session '{session_id}' not found.")
    try:
        if act in {"done", "next"}:
            SESSION_MANAGER.advance_step(session_id)
        elif act == "repeat":
            cur = SESSION_MANAGER.get_current_step(session_id)
            sess.tutor_instruction = cur.instruction
            sess.learner_speech = cur.instruction
            sess.last_instruction = cur.instruction
            sess.current_teaching_state = TeachingState.EXPLAINING
        elif act in {"help", "check"}:
            # corrective_guidance is internal lesson state; the session manager creates
            # learner_speech for this action in the active teaching language.
            SESSION_MANAGER.record_correction(session_id, body.feedback or "")
        elif act == "pause":
            SESSION_MANAGER.set_status(session_id, TeachingState.PAUSED, "PAUSED")
        elif act == "resume":
            SESSION_MANAGER.set_status(session_id, TeachingState.WAITING_FOR_ACTION, "ACTIVE")
        elif act == "stop":
            SESSION_MANAGER.set_status(session_id, TeachingState.STOPPED, "STOPPED")
            try:
                from backend.app.modules.m07_5_demo.router import (
                    cleanup_live_session_state_async,
                )

                await cleanup_live_session_state_async(session_id)
            except Exception:
                pass
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported action: {body.action}")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _session_snapshot(session_id)


@router.post("/api/v1/cp3/prepare")
async def prepare_autonomous_learning(req: PrepareLearningRequest) -> dict[str, Any]:
    """
    Input:
        req (PrepareLearningRequest):
            Natural-language goal, preferred language, proficiency, and learner ID.

    Processing:
        1. Ensure `.env` variables are loaded into `os.environ` even under `uvicorn --reload`.
        2. Run real M10 discovery (`Sarvam LLM` + `Tavily` + `YouTube`).
        3. Run real M11 / 11.1 / 11.3 planning (`Sarvam embeddinggemma-2` ranking,
           HTML acquisition, Neo4j AuraDB TLSv1.3 edge persistence + bounded expansion,
           Neon durable persistence).
        4. When `acquire_video=True`, attempt real `yt-dlp` + `FFmpeg` acquisition on top
           YouTube candidate(s) (cached, public non-DRM only, zero bypass) and ingest a real
           extracted frame through Module 03/04/05.
        5. Select optimal teaching mode dynamically with honest evidence-gated readiness.

    Output:
        dict[str, Any]: Unified Checkpoint 3 preparation result for all 8 UI screens.

    Edge Cases Considered:
        - Never fakes counts, frames, graph nodes, or unsupported verification claims.
        - Preserves zero additional background Gemma calls.
    """
    if _ENV_FILE.exists():
        load_dotenv(_ENV_FILE, override=False)

    stages: list[dict[str, Any]] = []
    goal_text = req.raw_goal.strip()
    if not goal_text:
        raise HTTPException(status_code=400, detail="raw_goal is required.")

    # Semantic, atomic, validated multi-stage cache extending data/cp3_cache/
    import time as _time

    from backend.app.modules.m11_curriculum_planning.schemas import (
        PersonalizedCurriculumPlan,
    )

    t_prep_start = _time.perf_counter()
    cache_status = "COLD_MISS"
    cache_reason = "force_refresh" if req.force_refresh else "cache_miss"
    cache_sim: float | None = None
    lock_key = compute_goal_key(
        goal_text, req.proficiency_level, req.acquire_video, req.preferred_language
    )
    async with _PREP_CACHE.get_lock(lock_key):
        if not req.force_refresh:
            hit = await _PREP_CACHE.lookup(
                raw_goal=goal_text,
                learner_id=req.learner_id,
                preferred_language=req.preferred_language,
                proficiency_level=req.proficiency_level,
                acquire_video=req.acquire_video,
                video_cache_root=_VIDEO_CACHE,
            )
            cache_status = hit.status
            cache_reason = hit.reason
            cache_sim = hit.similarity
            if hit.status in {"EXACT_HIT", "SEMANTIC_SHARED_HIT"} and hit.payload is not None:
                cached_payload = hit.payload
                cached_plan = PersonalizedCurriculumPlan.model_validate(
                    cached_payload["curriculum"]
                )
                g_nodes = [
                    (n.get("id", "") if isinstance(n, dict) else getattr(n, "id", ""))
                    for n in (cached_payload.get("graph") or {}).get("nodes", [])
                ]
                SESSION_MANAGER.store_curriculum(cached_plan, graph_node_ids=g_nodes)
                prep_ms = round((_time.perf_counter() - t_prep_start) * 1000, 2)
                cached_payload["cached"] = True
                cached_payload["cache"] = {
                    "status": hit.status,
                    "cache_key": hit.cache_key,
                    "similarity": hit.similarity,
                    "reason": hit.reason,
                    "reused_stages": hit.reused_stages,
                    "missing_stages": hit.missing_stages,
                    "prep_ms": prep_ms,
                }
                cached_payload["stages"] = [
                    {
                        "stage": f"Persistent Cache ({hit.status})",
                        "status": "COMPLETED",
                        "detail": (
                            f"sim={hit.similarity} • {len(hit.reused_stages)} stages reused "
                            f"in {prep_ms}ms (skipped discovery/fetch)"
                        ),
                    }
                ] + list(cached_payload.get("stages") or [])
                cached_tm = cached_payload.get("teaching_mode") or {}
                if cached_tm.get("classification_source") != "llm":
                    counts_c = cached_payload.get("counts") or {}
                    cached_payload["teaching_mode"] = await _select_teaching_mode(
                        goal_text,
                        cached_plan.target_skill,
                        acquired_count=int(counts_c.get("acquired", 0)),
                        ku_count=int(counts_c.get("knowledge_units", 0)),
                    )
                print(
                    f"[CP3 CACHE {hit.status}] key={hit.cache_key} sim={hit.similarity} "
                    f"prep_ms={prep_ms}ms goal={goal_text!r}",
                    flush=True,
                )
                return cached_payload

    # 1. Real M10 discovery
    d_cfg = load_discovery_config().model_copy(
        update={
            "learning_experience_compiler_enabled": True,
            "autonomous_resource_discovery_enabled": True,
            "max_queries": 3,
            "max_results_per_query": 3,
        }
    )
    m10 = ResourceDiscoveryService(config=d_cfg)
    disc = await m10.discover_resources(
        learner_id=req.learner_id,
        raw_goal=(
            f"{goal_text} (language: {req.preferred_language}, level: {req.proficiency_level})"
        ),
    )
    stages.append(
        {
            "stage": "Resource Discovery (Sarvam + Tavily + YouTube)",
            "status": "COMPLETED" if disc.discovered_candidates else "FAILED",
            "detail": (
                f"{len(disc.discovered_candidates)} resources discovered "
                f"across {disc.queries_executed} queries"
            ),
        }
    )

    # 2. Real M11 / 11.1 / 11.3 curriculum + Sarvam ranking + Neo4j + Neon
    m11_cfg = load_curriculum_planning_config().model_copy(
        update={
            "source_grounded_curriculum_enabled": True,
            "semantic_resource_ranking_enabled": True,
            "sarvam_embeddings_enabled": bool(os.getenv("SARVAM_API_KEY")),
            "source_grounded_graphrag_enabled": bool(os.getenv("NEO4J_URI")),
            "durable_curriculum_persistence_enabled": bool(os.getenv("POSTGRES_DSN")),
            "max_supplementary_rounds": 0,
        }
    )
    m11 = CurriculumPlanningService(config=m11_cfg, discovery_service=m10)
    plan = await m11.build_curriculum_plan(disc)
    from backend.app.core.config import get_settings
    from backend.app.modules.m12_checkpoint3.curriculum_localizer import (
        localize_curriculum_plan,
    )

    plan = await localize_curriculum_plan(plan, req.preferred_language, get_settings())
    stages.append(
        {
            "stage": "Sarvam embeddinggemma-2 Ranking + Curriculum",
            "status": "COMPLETED" if plan.selected_resource_ids else "PARTIALLY_COMPLETED",
            "detail": (
                f"{len(plan.selected_resource_ids)} selected, "
                f"{len(plan.modules)} modules, {len(plan.competencies)} competencies"
            ),
        }
    )

    # 3. Optional real yt-dlp + FFmpeg video acquisition (first accessible short non-DRM video)
    video_info: dict[str, Any] = {"acquired": False, "frames": []}
    extra_kus: list[str] = []
    if req.acquire_video:
        yt_urls = [
            c.canonical_url
            for c in disc.discovered_candidates
            if "youtube.com/watch" in c.canonical_url
        ][:4]
        for url in yt_urls:
            v_res = acquire_and_extract_educational_video(
                video_url=url,
                cache_root=_VIDEO_CACHE,
                max_duration_seconds=180,
                max_filesize_mb=25,
                max_frames=4,
                sample_fps=0.25,
            )
            if v_res.acquired:
                frame_urls = [
                    {
                        "frame_id": f.frame_id,
                        "timestamp_seconds": f.timestamp_seconds,
                        "url": f"/api/v1/cp3/frame/{v_res.video_id}/{Path(f.file_path).name}",
                        "size_bytes": f.size_bytes,
                    }
                    for f in v_res.frames
                ]
                video_info = {
                    "acquired": True,
                    "video_id": v_res.video_id,
                    "video_url": v_res.video_url,
                    "cached_reuse": v_res.cached_reuse,
                    "frames": frame_urls,
                    "audio_duration_seconds": v_res.audio_duration_seconds,
                    "transcript_preview": v_res.transcript_text[:400],
                }
                if v_res.frames:
                    m112 = MultimodalResourceIntegrationService(
                        config=MultimodalIntegrationConfig(
                            multimodal_resource_integration_enabled=True
                        )
                    )
                    fb = Path(v_res.frames[0].file_path).read_bytes()
                    ing = m112.ingest_local_bytes(
                        uuid.uuid4(),
                        uuid.uuid4(),
                        fb,
                        "frame_001.jpg",
                        source_url=v_res.video_url,
                        skill_name=plan.target_skill,
                    )
                    extra_kus.extend(ing.knowledge_unit_ids)
                break
        stages.append(
            {
                "stage": "Multimodal Video Acquisition (yt-dlp + FFmpeg)",
                "status": "COMPLETED" if video_info["acquired"] else "PARTIALLY_COMPLETED",
                "detail": (
                    f"{len(video_info['frames'])} real frames extracted "
                    f"({'cached' if video_info.get('cached_reuse') else 'downloaded'})"
                    if video_info["acquired"]
                    else "No short public video acquired; web/metadata retained"
                ),
            }
        )

    # 4. Real Neo4j AuraDB graph retrieval (with strict certifi TLS!)
    m113_cfg = load_module_11_3_config()
    graph = expand_procedural_graph_bounded(
        m113_cfg,
        [plan.target_skill] + [c.competency_id for c in plan.competencies[:4]],
        req.learner_id,
    )
    stages.append(
        {
            "stage": "Neo4j AuraDB Procedural Graph (TLSv1.3)",
            "status": "COMPLETED" if graph.relationships else "PARTIALLY_COMPLETED",
            "detail": (
                f"{len(graph.nodes)} nodes, {len(graph.relationships)} relationships "
                f"({graph.status})"
            ),
        }
    )

    all_kus = list(dict.fromkeys(plan.knowledge_unit_ids + extra_kus))
    total_acquired = len(plan.acquired_resource_ids) + (1 if video_info["acquired"] else 0)
    # Persist compiled curriculum in shared session manager so every lesson has a Start button
    SESSION_MANAGER.store_curriculum(
        plan,
        graph_node_ids=[
            (n.get("id", "") if isinstance(n, dict) else getattr(n, "id", "")) for n in graph.nodes
        ],
    )
    teaching_mode = await _select_teaching_mode(
        goal_text, plan.target_skill, acquired_count=total_acquired, ku_count=len(all_kus)
    )
    stages.append(
        {
            "stage": "Teaching Mode Router & Lesson Context",
            "status": "COMPLETED",
            "detail": f"Selected {teaching_mode['mode']} ({teaching_mode['readiness']})",
        }
    )

    prep_ms = round((_time.perf_counter() - t_prep_start) * 1000, 1)
    response_payload = {
        "cached": False,
        "cache": {
            "status": cache_status,
            "cache_key": lock_key,
            "similarity": cache_sim,
            "reason": cache_reason,
            "reused_stages": [],
            "missing_stages": ["full_preparation"],
            "prep_ms": prep_ms,
        },
        "stages": stages,
        "goal": disc.learning_goal.model_dump(mode="json"),
        "resources": [
            {
                "candidate_id": ev.candidate_id,
                "title": ev.title,
                "url": ev.canonical_url,
                "provider": ev.provider,
                "relevance_score": ev.relevance_score,
                "eligible": ev.eligible,
                "acquisition_state": ev.acquisition_state.value,
                "ranking_method": (
                    ev.ranking_breakdown.ranking_method if ev.ranking_breakdown else "lexical"
                ),
                "reasons": ev.evaluation_reasons[:2],
            }
            for ev in plan.resource_evaluations
        ],
        "video_evidence": video_info,
        "knowledge_unit_ids": all_kus,
        "graph": graph.model_dump(mode="json"),
        "curriculum": plan.model_dump(mode="json"),
        "teaching_mode": teaching_mode,
        "counts": {
            "discovered": len(disc.discovered_candidates),
            "selected": len(plan.selected_resource_ids),
            "acquired": total_acquired,
            "knowledge_units": len(all_kus),
            "graph_nodes": len(graph.nodes),
            "graph_relationships": len(graph.relationships),
            "modules": len(plan.modules),
            "lessons": sum(len(m.lessons) for m in plan.modules),
        },
    }
    saved_key = await _PREP_CACHE.save(
        raw_goal=goal_text,
        proficiency_level=req.proficiency_level,
        acquire_video=req.acquire_video,
        payload=response_payload,
        preferred_language=req.preferred_language,
    )
    if saved_key:
        print(f"[CP3 CACHE SAVED] key={saved_key} prep_ms={prep_ms}ms", flush=True)
    return response_payload
