"""FastAPI routes exposing Module 08 Adaptive Multimodal Skill Verification Engine (AMVE)."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from backend.app.modules.m08_skill_verification.perception import (
    assess_physical_frame_quality,
    extract_circle_features,
    extract_handwriting_a_features,
)
from backend.app.modules.m08_skill_verification.schemas import (
    SkillVerificationResult,
    VerificationPlan,
    VerificationToolSpecification,
)
from backend.app.modules.m08_skill_verification.service import AMVEService

router = APIRouter(prefix="/api/v1/amve", tags=["Module 08 - AMVE Skill Verification"])

_SERVICE = AMVEService()
_CAMERA_TEST_HTML_PATH = Path(__file__).with_name("camera_test.html")


class ExecuteFrameRequest(BaseModel):
    """Payload containing a base64-encoded camera ROI frame for Tier 1 AMVE testing."""

    session_id: str = "tier1_camera_test"
    template_name: str
    image_base64: str
    source_generation: int = 1
    action_in_progress: bool = False


class ExecuteFrameResponse(BaseModel):
    """Combined frame quality metrics, extracted OpenCV features, and AMVE result."""

    frame_quality: dict[str, Any]
    observed_features: dict[str, Any]
    result: SkillVerificationResult


def _decode_base64_rgb_frame(image_base64: str) -> np.ndarray:
    """
    Input:
        image_base64 (str):
            Raw base64 string or data URL (`data:image/jpeg;base64,...`).

    Processing:
        1. Strip optional data URL header.
        2. Base64-decode bytes into numpy uint8 buffer.
        3. Decode via OpenCV and convert BGR to RGB.

    Output:
        np.ndarray: Decoded RGB image array.

    Edge Cases Considered:
        - Raises HTTP 400 cleanly on malformed base64 or undecodable image bytes.
    """
    payload = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
    try:
        raw = base64.b64decode(payload, validate=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 image: {exc}") from exc
    buf = np.frombuffer(raw, dtype=np.uint8)
    bgr = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        raise HTTPException(status_code=400, detail="Could not decode camera image bytes.")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


class ExecutePlanRequest(BaseModel):
    """Payload to execute a validated declarative verification plan deterministically."""

    session_id: str
    plan: VerificationPlan
    expected_features: dict[str, Any] = {}
    observed_features: dict[str, Any] = {}
    frame_id: str = ""
    source_generation: int = 1
    action_in_progress: bool = False


@router.get("/tools", response_model=list[VerificationToolSpecification])
async def list_verification_tools() -> list[VerificationToolSpecification]:
    """
    Input:
        None.

    Processing:
        1. Return registered allowlisted perception and mathematical tool metadata.

    Output:
        list[VerificationToolSpecification]: Tool specifications catalog.

    Edge Cases Considered:
        - Safe read-only response with zero side effects.
    """
    return _SERVICE.registry.list_tools()


@router.get("/math-operations", response_model=list[str])
async def list_math_operations() -> list[str]:
    """
    Input:
        None.

    Processing:
        1. Return allowlisted declarative loss DSL operation names.

    Output:
        list[str]: Sorted allowlisted operation identifiers.

    Edge Cases Considered:
        - Confirms arbitrary Python `eval`/`exec` expressions are prohibited.
    """
    return _SERVICE.registry.list_math_operations()


@router.get("/plans/{template_name}", response_model=VerificationPlan)
async def get_template_plan(template_name: str) -> VerificationPlan:
    """
    Input:
        template_name (str): One of `handwriting_a`, `drawing_circle`, or `running_stitch`.

    Processing:
        1. Build (or return cached) validated provisional verification plan.

    Output:
        VerificationPlan: Declarative versioned verification plan.

    Edge Cases Considered:
        - Raises HTTP 404 cleanly for unknown template identifiers.
    """
    key = template_name.strip().lower()
    if key == "handwriting_a":
        plan = _SERVICE.planner.build_handwriting_letter_a_plan()
    elif key == "drawing_circle":
        plan = _SERVICE.planner.build_drawing_circle_plan()
    elif key == "running_stitch":
        plan = _SERVICE.planner.build_running_stitch_plan()
    else:
        raise HTTPException(status_code=404, detail=f"Unknown plan template: {template_name}")
    _SERVICE.plan_cache.put(plan)
    return plan


@router.post("/execute", response_model=SkillVerificationResult)
async def execute_verification_plan(req: ExecutePlanRequest) -> SkillVerificationResult:
    """
    Input:
        req (ExecutePlanRequest):
            Session metadata, validated plan, expected features, and observed features.

    Processing:
        1. Execute validated declarative loss DSL, critical constraints, evidence
           coverage, and component-level error localization deterministically.

    Output:
        SkillVerificationResult:
            Verdict, losses, coverage, localized errors, and accessible annotations.

    Edge Cases Considered:
        - Rejects unsupported operations explicitly with `UNSUPPORTED` verdict.
        - Never copies expected features into observed features.
    """
    return _SERVICE.execute_plan(
        session_id=req.session_id,
        plan=req.plan,
        expected_features=req.expected_features,
        observed_features=req.observed_features,
        frame_id=req.frame_id,
        source_generation=req.source_generation,
        action_in_progress=req.action_in_progress,
    )


@router.get("/camera-test", response_class=HTMLResponse)
async def serve_camera_test_page() -> HTMLResponse:
    """
    Input:
        None.

    Processing:
        1. Load the standalone Tier 1 live camera test HTML page.

    Output:
        HTMLResponse: Self-contained webcam + SVG annotation test UI.

    Edge Cases Considered:
        - Raises HTTP 404 cleanly if the HTML file is missing.
    """
    if not _CAMERA_TEST_HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="camera_test.html not found")
    return HTMLResponse(_CAMERA_TEST_HTML_PATH.read_text(encoding="utf-8"))


@router.post("/execute-frame", response_model=ExecuteFrameResponse)
async def execute_verification_frame(req: ExecuteFrameRequest) -> ExecuteFrameResponse:
    """
    Input:
        req (ExecuteFrameRequest):
            Base64 camera ROI image and template (`drawing_circle` or `handwriting_a`).

    Processing:
        1. Decode RGB frame and measure sharpness/brightness quality.
        2. Run CPU OpenCV feature extraction for the selected Tier 1 template.
        3. Execute the corresponding validated declarative AMVE plan.

    Output:
        ExecuteFrameResponse: Frame quality, observed features, and AMVE verdict/annotations.

    Edge Cases Considered:
        - Rejects unsupported templates (e.g. `running_stitch` until calibrated) with HTTP 400.
        - Explicitly notes that `handwriting_a` assumes learner is attempting letter `A`
          and checks structural crossbar/proportions without neural OCR classification.
    """
    key = req.template_name.strip().lower()
    if key not in {"drawing_circle", "handwriting_a"}:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Live frame extraction supports 'drawing_circle' or 'handwriting_a' "
                f"(got '{req.template_name}')."
            ),
        )

    rgb = _decode_base64_rgb_frame(req.image_base64)
    quality = assess_physical_frame_quality(rgb)
    frame_id = f"cam_{int(time.time() * 1000)}"

    if key == "drawing_circle":
        plan = _SERVICE.planner.build_drawing_circle_plan()
        expected: dict[str, Any] = {"circularity": 1.0}
        observed = extract_circle_features(rgb)
    else:
        plan = _SERVICE.planner.build_handwriting_letter_a_plan()
        expected = {"crossbar_relative_height": 0.58, "aspect_ratio": 0.78}
        observed = extract_handwriting_a_features(rgb)
        if observed:
            # Tier 1 guided template assumes learner is practicing capital 'A'.
            observed["character_identity"] = "A"

    result = _SERVICE.execute_plan(
        session_id=req.session_id,
        plan=plan,
        expected_features=expected,
        observed_features=observed,
        frame_id=frame_id,
        source_generation=req.source_generation,
        action_in_progress=req.action_in_progress,
    )
    if key == "handwriting_a":
        result.limitations.append(
            "Tier 1 guided mode assumes target letter is 'A' (no neural OCR classifier)."
        )
    return ExecuteFrameResponse(
        frame_quality=quality,
        observed_features=observed,
        result=result,
    )
