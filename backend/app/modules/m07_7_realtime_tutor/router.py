"""FastAPI endpoints exposing Module 7.7 capabilities, events, and diagnostics."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from backend.app.core.config import AppSettings
from backend.app.core.dependencies import get_app_settings
from backend.app.core.exceptions import ConfigurationError, ProviderError
from backend.app.modules.m07_5_demo import router as demo_router
from backend.app.modules.m07_5_demo.procedural_verifier import (
    compare_procedural_states,
    generate_tutor_feedback,
)
from backend.app.modules.m07_5_demo.sarvam_adapters import (
    BULBUL_MODEL,
    synthesize_sarvam_speech,
)
from backend.app.modules.m07_5_demo.screen_observer import extract_screen_observations
from backend.app.modules.m07_6_companion.frame_change_detector import RibbonFrameChangeDetector
from backend.app.modules.m07_7_realtime_tutor.actions import (
    ActionLifecycleManager,
    detect_action_completion,
    estimate_learner_intent,
)
from backend.app.modules.m07_7_realtime_tutor.conversation import TurnManager
from backend.app.modules.m07_7_realtime_tutor.enums import MediaSourceType
from backend.app.modules.m07_7_realtime_tutor.intervention import (
    InterventionMemory,
    InterventionScheduler,
    evaluate_intervention_policy,
)
from backend.app.modules.m07_7_realtime_tutor.perception import CapabilityRegistry
from backend.app.modules.m07_7_realtime_tutor.schemas import UniversalObservedState
from backend.app.modules.m07_7_realtime_tutor.temporal import (
    StateStabilizer,
    StateTransitionDetector,
    TemporalContextManager,
)
from backend.app.modules.m07_7_realtime_tutor.verification import (
    DeviationDetector,
    verify_temporal_action,
)

router = APIRouter(prefix="/api/v1/rt", tags=["Module 7.7 - Real-Time Action & Proactive Tutor"])

_CAPABILITIES = CapabilityRegistry()
_STABILIZER = StateStabilizer()
_TRANSITION_DETECTOR = StateTransitionDetector()
_CONTEXT_MGR = TemporalContextManager()
_ACTION_MGR = ActionLifecycleManager()
_DEVIATION_DETECTOR = DeviationDetector(confirmation_delay_ms=2500.0)
_SCHEDULER = InterventionScheduler()
_TURN_MGR = TurnManager()
_FRAME_DIFF = RibbonFrameChangeDetector(diff_threshold=3.0, force_refresh_seconds=60.0)
_MEMORIES: dict[str, InterventionMemory] = {}
_STATE_VERSIONS: dict[str, int] = {}
_LAST_SPOKEN_KEY: dict[str, str] = {}
_LAST_DIAGNOSTICS: dict[str, dict[str, object]] = {}


@router.get("/capabilities")
async def list_capabilities(
    source_type: MediaSourceType = MediaSourceType.DESKTOP_SCREEN,
    features: str = "UI_STATE,OCR_TEXT",
) -> dict[str, object]:
    """
    Input:
        source_type (MediaSourceType):
            Input stream category (DESKTOP_SCREEN, CAMERA, MOBILE_SCREEN, etc.).
        features (str):
            Comma-separated feature types requested by the current lesson step.

    Processing:
        1. Query `CapabilityRegistry` for matching available tools and explicit limitations.

    Output:
        dict[str, object]:
            Selected capability descriptors and honest unavailable-feature limitations.

    Edge Cases Considered:
        - Reports unavailable vocational detectors explicitly instead of fabricating support.
    """
    req_list = [f.strip() for f in features.split(",") if f.strip()]
    selected, limitations = _CAPABILITIES.select_for_requirements(source_type, req_list)
    return {
        "source_type": source_type.value,
        "selected": [c.model_dump() for c in selected],
        "limitations": limitations,
    }


@router.post("/evaluate-state")
async def evaluate_semantic_state(
    observed: UniversalObservedState,
    step_id: str,
    expected_conditions: dict[str, Any],
    is_motion_active: bool = False,
    learner_asked_question: bool = False,
) -> dict[str, object]:
    """
    Input:
        observed (UniversalObservedState):
            Skill-independent observation originating from any media source.
        step_id (str):
            Current practical step identifier.
        expected_conditions (dict[str, Any]):
            Required postconditions as `{attribute: expected_value}`.
        is_motion_active (bool):
            Whether Layer 1 still detects active motion/editing.
        learner_asked_question (bool):
            True when learner explicitly asked a question.

    Processing:
        1. Stabilize observation (debounce flicker / ignore out-of-order frames).
        2. Detect semantic `StateTransition` against prior stable state.
        3. Evaluate causal action completion & learner intent.
        4. Run temporal verification + persistence-aware deviation & self-correction detection.
        5. Evaluate proactive intervention policy (silence vs correct vs advance vs cancel).

    Output:
        dict[str, object]:
            Full causal decision trace including transition, lifecycle, verification,
            and intervention decision.

    Edge Cases Considered:
        - Works identically across screen, camera, and conversational tasks.
    """
    now_ms = time.monotonic() * 1000.0
    sid = observed.session_id
    prev_obs = (
        _CONTEXT_MGR.recent_observations(sid)[-1]
        if _CONTEXT_MGR.recent_observations(sid)
        else None
    )
    stable, changed = _STABILIZER.update(observed)
    if stable is None:
        return {"status": "awaiting_stable_state"}

    transition = None
    if changed:
        _STATE_VERSIONS[sid] = _STATE_VERSIONS.get(sid, 0) + 1
        _CONTEXT_MGR.record_observation(stable)
        transition = _TRANSITION_DETECTOR.detect(prev_obs, stable)
        if transition is not None:
            _CONTEXT_MGR.record_transition(transition)

    action = _ACTION_MGR.get_or_create(sid, step_id, f"Perform {step_id}", now_ms)
    completion = detect_action_completion(expected_conditions, stable, action, is_motion_active)
    _ACTION_MGR.update_lifecycle(sid, completion.lifecycle, now_ms)

    verification, confirmed, self_corr = verify_temporal_action(
        session_id=sid,
        step_id=step_id,
        expected_conditions=expected_conditions,
        observed=stable,
        completion=completion,
        deviation_detector=_DEVIATION_DETECTOR,
        now_ms=now_ms,
    )
    intent = estimate_learner_intent(
        transition=transition,
        expected_conditions=expected_conditions,
        asked_question=learner_asked_question,
        was_deviating=bool(verification.detected_deviations) or self_corr,
    )

    memory = _MEMORIES.setdefault(sid, InterventionMemory())
    turn = _TURN_MGR.get(sid)
    decision = evaluate_intervention_policy(
        session_id=sid,
        verification=verification,
        memory=memory,
        now_ms=now_ms,
        state_version=_STATE_VERSIONS.get(sid, 0),
        mistake_confirmed=confirmed,
        self_corrected=self_corr,
        learner_asked_question=learner_asked_question,
        learner_is_speaking=turn.learner_speaking,
        tutor_is_speaking=turn.tutor_speaking,
    )
    _SCHEDULER.enqueue(decision)

    return {
        "state_changed": changed,
        "state_version": _STATE_VERSIONS.get(sid, 0),
        "transition": transition.model_dump() if transition else None,
        "action_lifecycle": completion.lifecycle.value,
        "intent": intent.value,
        "verification": verification.model_dump(),
        "mistake_confirmed": confirmed,
        "self_corrected": self_corr,
        "intervention": decision.model_dump(),
        "cancelled_pending_count": _SCHEDULER.cancelled_count,
    }


@router.post("/live-tick")
async def live_call_tick(
    session_id: str = Form(...),
    language: str = Form("hi-IN"),
    force: bool = Form(False),
    screenshot: UploadFile = File(...),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Active live-call session identifier.
        language (str):
            Preferred teaching language code (`hi-IN` or `en-IN`).
        force (bool):
            Optional override used only by diagnostics/manual fallback.
        screenshot (UploadFile):
            Live frame captured automatically from screen sharing or camera.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Run fast local frame-change detection; skip unchanged frames silently.
        2. Execute real full-window `RapidOCR` in a worker thread.
        3. Feed the resulting `UniversalObservedState` through Module 7.7's causal
           `StateStabilizer` -> `StateTransitionDetector` -> `ActionLifecycleManager`
           -> `DeviationDetector` -> `evaluate_intervention_policy()`.
        4. Speak proactively via live **Sarvam LLM (`sarvam-105b-conversations`)** and
           live **Sarvam Bulbul v3 TTS (`bulbul:v3`)** ONLY when the policy sets
           `should_speak=True` (remaining silent during normal progress & self-correction).
        5. Share latest full-screen context with `/api/v1/demo/ask` for natural voice Q&A.

    Output:
        dict[str, object]:
            Live reactive call state (`status`, `should_speak`, `caption`, optional
            `audio_base64`, `observed_state`, `intervention`, real latencies).

    Edge Cases Considered:
        - Returns `WAITING_FOR_LEARNER` silently when frames are unchanged.
        - Never repeats identical correction before cooldown or state change.
        - Cancels pending feedback cleanly when learner self-corrects.
    """
    t0 = time.perf_counter()
    now_ms = time.monotonic() * 1000.0
    image_bytes = await screenshot.read()

    should_run, mad, detect_ms = _FRAME_DIFF.evaluate(session_id, image_bytes, force=force)
    if not should_run:
        return {
            "skipped": True,
            "ui_status": "WAITING_FOR_LEARNER",
            "should_speak": False,
            "mad": mad,
            "change_detect_ms": detect_ms,
        }

    from backend.app.modules.m12_checkpoint3.lesson_runtime import SESSION_MANAGER as cp3_sessions

    cp3_session = cp3_sessions.get_session(session_id)
    if cp3_session is None:
        return {
            "skipped": False,
            "ui_status": "NO_LESSON_GOAL",
            "should_speak": False,
            "caption": "",
            "audio_base64": None,
            "intervention": {
                "intervention_type": "WAIT",
                "should_speak": False,
                "reason_codes": ["NO_LESSON_GOAL"],
            },
            "ocr_ms": 0.0,
            "llm_ms": 0.0,
            "tts_ms": None,
            "total_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    current_step = cp3_sessions.get_current_step(session_id)

    observed_raw = await asyncio.to_thread(
        extract_screen_observations,
        image_bytes,
        session_id,
        allow_cache=True,
        max_cache_age_s=6.0,
        non_blocking=True,
        generic_perception=True,
    )
    if observed_raw is None:
        return {
            "skipped": True,
            "ui_status": "WAITING_FOR_LEARNER",
            "should_speak": False,
            "reason": "OCR_BUSY_DROPPED_STALE_TICK",
        }
    cp3_session.current_observed_state["screen_summary"] = str(observed_raw)
    print(
        f"[LIVE DEBUG: OCR] session={session_id} app={observed_raw.application_name} "
        f"tab={observed_raw.active_ui_tab} conf={observed_raw.confidence} "
        f"ocr_ms={observed_raw.ocr_latency_ms} evidence={observed_raw.supporting_evidence} "
        f"raw_sample={observed_raw.visible_text[:8]}",
        flush=True,
    )

    # Verify only against the persisted step result. Application identity is not
    # a correctness condition; unclear evidence is never treated as success.
    expected_results = [
        str(current_step.expected_post_state or "").strip(),
        *[str(v).strip() for v in current_step.observable_completion_conditions if str(v).strip()],
    ]
    observed_text = " ".join(
        [
            *observed_raw.visible_text,
            *observed_raw.visible_ui_elements,
            observed_raw.current_application_state,
            *observed_raw.supporting_evidence,
        ]
    ).casefold()
    clear = bool(observed_text.strip()) and observed_raw.confidence >= 0.35
    matched = clear and any(
        result.casefold() in observed_text for result in expected_results if result
    )
    ui_st = "VERIFIED" if matched else ("INSUFFICIENT_EVIDENCE" if not clear else "ACTION_NOT_VERIFIED")
    if matched:
        cp3_sessions.advance_step(session_id)
    else:
        diag = {
            "session_id": session_id,
            "captured_at_monotonic": time.monotonic(),
            "raw_ocr_sample": observed_raw.visible_text[:25],
            "supporting_evidence": observed_raw.supporting_evidence,
            "ocr_provider": observed_raw.provider_name,
            "mock_mode_setting": settings.mock_mode,
            "ui_status": ui_st,
            "should_speak": False,
            "reason": "EXPECTED_SCREEN_RESULT_NOT_VERIFIED",
        }
        _LAST_DIAGNOSTICS[session_id] = diag
        return {
            "skipped": False,
            "ui_status": ui_st,
            "should_speak": False,
            "caption": "",
            "audio_base64": None,
            "current_step": current_step.model_dump(mode="json"),
            "observed_state": observed_raw.model_dump(mode="json"),
            "intervention": {
                "intervention_type": "WAIT",
                "should_speak": False,
                "reason_codes": [ui_st],
            },
            "ocr_ms": observed_raw.ocr_latency_ms,
            "llm_ms": 0.0,
            "tts_ms": None,
            "total_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    _LAST_DIAGNOSTICS[session_id] = {
        "session_id": session_id,
        "ui_status": ui_st,
        "should_speak": False,
        "ocr_ms": observed_raw.ocr_latency_ms,
        "total_ms": round((time.perf_counter() - t0) * 1000, 1),
    }
    return {
        "skipped": False,
        "ui_status": ui_st,
        "should_speak": False,
        "caption": "",
        "audio_base64": None,
        "current_step": current_step.model_dump(mode="json"),
        "observed_state": observed_raw.model_dump(mode="json"),
        "intervention": {
            "intervention_type": "ADVANCE_STEP",
            "should_speak": False,
            "reason_codes": ["EXPECTED_SCREEN_RESULT_VERIFIED"],
        },
        "ocr_ms": observed_raw.ocr_latency_ms,
        "llm_ms": 0.0,
        "tts_ms": None,
        "total_ms": round((time.perf_counter() - t0) * 1000, 1),
    }

    universal = UniversalObservedState(
        session_id=session_id,
        source_id="live_call",
        observed_at=time.monotonic(),
        detected_entities=list(observed_raw.visible_ui_elements[:20]),
        semantic_attributes={
            "active_ui_tab": observed_raw.active_ui_tab,
            "application_name": observed_raw.application_name,
        },
        visible_text=list(observed_raw.visible_text),
        application_context=observed_raw.application_name,
        supporting_evidence=list(observed_raw.supporting_evidence),
        observation_confidence=observed_raw.confidence,
        limitations=list(observed_raw.limitations),
    )

    prev_obs = (
        _CONTEXT_MGR.recent_observations(session_id)[-1]
        if _CONTEXT_MGR.recent_observations(session_id)
        else None
    )
    stable, changed = _STABILIZER.update(universal)
    if stable is None:
        return {"skipped": False, "ui_status": "UNDERSTANDING_ACTION", "should_speak": False}

    transition = None
    if changed:
        _STATE_VERSIONS[session_id] = _STATE_VERSIONS.get(session_id, 0) + 1
        _CONTEXT_MGR.record_observation(stable)
        transition = _TRANSITION_DETECTOR.detect(prev_obs, stable)
        if transition is not None:
            _CONTEXT_MGR.record_transition(transition)

    exp_dict = {
        c.attribute: c.expected_value
        for c in current_step.expected_state.required_conditions
        if c.attribute == "active_ui_tab"
    }
    action = _ACTION_MGR.get_or_create(
        session_id, current_step.step_id, current_step.title, now_ms
    )
    completion = detect_action_completion(exp_dict, stable, action, is_motion_active=False)
    _ACTION_MGR.update_lifecycle(session_id, completion.lifecycle, now_ms)

    verification_rt, confirmed, self_corr = verify_temporal_action(
        session_id=session_id,
        step_id=current_step.step_id,
        expected_conditions=exp_dict,
        observed=stable,
        completion=completion,
        deviation_detector=_DEVIATION_DETECTOR,
        now_ms=now_ms,
    )
    memory = _MEMORIES.setdefault(session_id, InterventionMemory())
    turn = _TURN_MGR.get(session_id)
    decision = evaluate_intervention_policy(
        session_id=session_id,
        verification=verification_rt,
        memory=memory,
        now_ms=now_ms,
        state_version=_STATE_VERSIONS.get(session_id, 0),
        mistake_confirmed=confirmed,
        self_corrected=self_corr,
        learner_is_speaking=turn.learner_speaking,
        tutor_is_speaking=turn.tutor_speaking,
    )
    _SCHEDULER.enqueue(decision)

    spoken_key = (
        f"{current_step.step_id}:{observed_raw.active_ui_tab}:"
        f"{decision.intervention_type.value}"
    )
    audio_b64: str | None = None
    caption = ""
    tts_ms: float | None = None
    llm_ms: float = 0.0
    llm_model = "rule-based"
    should_speak = decision.should_speak and (
        force or _LAST_SPOKEN_KEY.get(session_id) != spoken_key
    )

    if should_speak:
        ver_demo = compare_procedural_states(current_step.expected_state, observed_raw)
        fb = await generate_tutor_feedback(
            settings=settings,
            step=current_step,
            observed=observed_raw,
            verification=ver_demo,
            language=language,
        )
        caption = fb.spoken_feedback
        from backend.app.modules.m07_8_live_conversation.incremental_tutor_stream import (
            decode_structured_speech,
            looks_like_structured_reply,
        )
        if looks_like_structured_reply(caption):
            structured = decode_structured_speech(caption)
            caption = str(structured.get("speech") or "").strip() if structured else ""
        llm_ms = fb.reasoning_latency_ms
        llm_model = fb.reasoning_model

        has_key = (
            settings.sarvam_api_key is not None
            and bool(settings.sarvam_api_key.get_secret_value().strip())
        )
        if has_key:
            try:
                audio_b64, tts_ms, _ = await synthesize_sarvam_speech(
                    settings=settings,
                    text=caption,
                    language_code=language,
                    speaker=settings.sarvam_tts_speaker,
                )
            except (ConfigurationError, ProviderError):
                audio_b64 = None

        _LAST_SPOKEN_KEY[session_id] = spoken_key
        memory.last_intervention_delivered_at_ms = now_ms
        if fb.advance_step:
            # The teaching session owns progression; a policy hint alone is not verification.
            current_step = cp3_sessions.get_current_step(session_id)

    ui_status = (
        "TUTOR_SPEAKING"
        if audio_b64
        else "INTERRUPTED"
        if self_corr
        else "WAITING_FOR_LEARNER"
        if not should_speak
        else "UNDERSTANDING_ACTION"
    )
    total_ms = round((time.perf_counter() - t0) * 1000, 1)
    _LAST_DIAGNOSTICS[session_id] = {
        "session_id": session_id,
        "captured_at_monotonic": time.monotonic(),
        "detected_application": observed_raw.application_name,
        "active_ui_tab": observed_raw.active_ui_tab,
        "tab_scores": observed_raw.tab_scores,
        "raw_ocr_sample": observed_raw.visible_text[:25],
        "supporting_evidence": observed_raw.supporting_evidence,
        "ocr_provider": observed_raw.provider_name,
        "llm_model": llm_model,
        "tts_model": BULBUL_MODEL,
        "mock_mode_setting": settings.mock_mode,
        "ui_status": ui_status,
        "should_speak": should_speak,
        "intervention_type": decision.intervention_type.value,
        "reason_codes": decision.reason_codes,
    }
    return {
        "skipped": False,
        "ui_status": ui_status,
        "should_speak": should_speak,
        "caption": caption,
        "audio_base64": audio_b64,
        "current_step": current_step.model_dump(mode="json"),
        "observed_state": observed_raw.model_dump(mode="json"),
        "intervention": decision.model_dump(),
        "self_corrected": self_corr,
        "mistake_confirmed": confirmed,
        "ocr_ms": observed_raw.ocr_latency_ms,
        "llm_ms": llm_ms,
        "llm_model": llm_model,
        "tts_ms": tts_ms,
        "tts_model": BULBUL_MODEL,
        "total_ms": total_ms,
    }


@router.get("/diagnostics")
async def get_live_diagnostics(
    session_id: str = "desktop_live_call",
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, object]:
    """
    Input:
        session_id (str):
            Session identifier to inspect.
        settings (AppSettings):
            Injected application settings.

    Processing:
        1. Return honest runtime provider summary and the latest real observation
           diagnostics record (never exposing API keys).

    Output:
        dict[str, object]:
            Active providers, mock status, latest OCR sample, frame hash, and decision reason.

    Edge Cases Considered:
        - Clearly distinguishes Module 1 `mock_mode` setting from active live Sarvam adapters.
    """
    has_sarvam = (
        settings.sarvam_api_key is not None
        and bool(settings.sarvam_api_key.get_secret_value().strip())
    )
    return {
        "providers": {
            "app_factory_mode": settings.ai_provider,
            "app_factory_mock_mode": settings.mock_mode,
            "live_ocr_provider": "RapidOCR (ONNX CPU)",
            "live_ocr_model": "rapidocr-onnxruntime",
            "live_llm_provider": "Sarvam AI" if has_sarvam else "deterministic-fallback",
            "live_llm_model": settings.sarvam_text_model if has_sarvam else "rule-based",
            "live_stt_provider": "Sarvam AI" if has_sarvam else "UNCONFIGURED",
            "live_stt_model": settings.sarvam_stt_model if has_sarvam else "none",
            "live_tts_provider": "Sarvam AI" if has_sarvam else "UNCONFIGURED",
            "live_tts_model": settings.sarvam_tts_model if has_sarvam else "none",
        },
        "latest_observation": _LAST_DIAGNOSTICS.get(session_id),
    }


@router.get("/latest-frame", include_in_schema=False)
async def view_latest_llm_frame() -> FileResponse:
    """
    Input:
        None.

    Processing:
        1. Return the latest exact screenshot bytes saved under
           `data/debug_frames/latest_sent_to_llm.jpg` (gitignored).

    Output:
        FileResponse:
            Latest JPEG image actually sent to OCR + Sarvam LLM.

    Edge Cases Considered:
        - Returns 404 JSON if no live question frame has been captured yet.
    """
    img_path = Path("data/debug_frames/latest_sent_to_llm.jpg")
    if not img_path.is_file():
        return JSONResponse(
            status_code=404,
            content={"detail": "No debug frame captured yet. Ask one question first."},
        )  # type: ignore[return-value]
    return FileResponse(img_path, media_type="image/jpeg")
