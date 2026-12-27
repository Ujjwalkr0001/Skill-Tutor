"""FastAPI routes exposing Module 09 additive skill-agnostic generalization."""

from __future__ import annotations

import base64
from typing import Any

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.modules.m09_skill_generalization.schemas import (
    CapabilityMetadata,
    ExecutionEnvironment,
    GeneralizedPlanBundle,
    LearningObjectiveInput,
)
from backend.app.modules.m09_skill_generalization.service import SkillGeneralizationService

router = APIRouter(prefix="/api/v1/m09", tags=["Module 09 - Skill Generalization"])

_SERVICE = SkillGeneralizationService()


class PreparePlanRequest(BaseModel):
    """Payload requesting offline feature discovery, gap analysis, and pipeline generation."""

    objective: LearningObjectiveInput
    environment: ExecutionEnvironment | None = None
    expected_state_version: int = 1
    source_evidence_version: int = 1


class ExecuteGeneralizedFrameRequest(BaseModel):
    """Payload executing a prepared Module 09 bundle on a base64 camera image."""

    session_id: str = "m09_session"
    bundle: GeneralizedPlanBundle
    image_base64: str
    expected_features: dict[str, Any] = Field(default_factory=dict)
    source_generation: int = 1
    action_in_progress: bool = False


@router.get("/status")
async def get_generalization_status() -> dict[str, Any]:
    """
    Input:
        None.

    Processing:
        1. Return active feature flag, execution mode, and background Gemma call policy.

    Output:
        dict[str, Any]: Module 09 runtime status snapshot.

    Edge Cases Considered:
        - Confirms `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false` protects existing baseline.
    """
    return {
        "dynamic_skill_generalization_enabled": (
            _SERVICE.config.dynamic_skill_generalization_enabled
        ),
        "execution_mode": _SERVICE.config.execution_mode.value,
        "shadow_cloud_calls_enabled": _SERVICE.config.shadow_cloud_calls_enabled,
        "additional_background_gemma_calls": 0,
        "tool_registry_version": _SERVICE.capability_registry.version,
    }


@router.get("/capabilities", response_model=list[CapabilityMetadata])
async def list_capabilities() -> list[CapabilityMetadata]:
    """
    Input:
        None.

    Processing:
        1. Return searchable local perception capabilities registered in Module 09.

    Output:
        list[CapabilityMetadata]: Approved local tools and capabilities.

    Edge Cases Considered:
        - Safe read-only response with zero side effects.
    """
    return _SERVICE.capability_registry.list_capabilities()


@router.post("/prepare-plan", response_model=GeneralizedPlanBundle)
async def prepare_generalized_plan(req: PreparePlanRequest) -> GeneralizedPlanBundle:
    """
    Input:
        req (PreparePlanRequest): Learning objective, environment, and version tags.

    Processing:
        1. Run offline discovery, DAG build, gap analysis, tool composition,
           M08 mathematical strategy generation, validation, and caching.

    Output:
        GeneralizedPlanBundle: Validated executable bundle or explicit capability gap report.

    Edge Cases Considered:
        - Never executes arbitrary code or installs dependencies automatically.
    """
    return _SERVICE.prepare_plan(
        objective=req.objective,
        environment=req.environment,
        expected_state_version=req.expected_state_version,
        source_evidence_version=req.source_evidence_version,
    )


@router.post("/execute-frame")
async def execute_generalized_frame(req: ExecuteGeneralizedFrameRequest) -> dict[str, Any]:
    """
    Input:
        req (ExecuteGeneralizedFrameRequest):
            Prepared bundle, base64 image frame, and expected values.

    Processing:
        1. Decode base64 RGB frame safely.
        2. Run CPU OpenCV perception pipeline and delegate scoring to Module 08 AMVE.

    Output:
        dict[str, Any]: Quality metrics, observed features, verdict, and annotations.

    Edge Cases Considered:
        - Raises HTTP 400 on malformed image data cleanly.
    """
    payload = req.image_base64.split(",", 1)[1] if "," in req.image_base64 else req.image_base64
    try:
        raw = base64.b64decode(payload, validate=False)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 image: {exc}") from exc
    bgr = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        raise HTTPException(status_code=400, detail="Could not decode camera image bytes.")
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return _SERVICE.execute_bundle_on_frame(
        bundle=req.bundle,
        frame=rgb,
        expected_features=req.expected_features,
        session_id=req.session_id,
        source_generation=req.source_generation,
        action_in_progress=req.action_in_progress,
    )
