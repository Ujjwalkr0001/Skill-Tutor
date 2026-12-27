"""FastAPI routes exposing Module 11 resource evaluation and adaptive curriculum planning."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.modules.m10_resource_discovery.schemas import ResourceDiscoveryResult
from backend.app.modules.m11_curriculum_planning.schemas import PersonalizedCurriculumPlan
from backend.app.modules.m11_curriculum_planning.service import CurriculumPlanningService

router = APIRouter(prefix="/api/v1/m11", tags=["Module 11 - Adaptive Curriculum Planning"])

_SERVICE = CurriculumPlanningService()


class BuildCurriculumRequest(BaseModel):
    """Payload consuming a completed or partial Module 10 ResourceDiscoveryResult."""

    discovery_result: ResourceDiscoveryResult
    curriculum_version: int = 1
    resource_collection_version: int = 1


@router.get("/status")
async def get_curriculum_planner_status() -> dict[str, Any]:
    """
    Input:
        None.

    Processing:
        1. Return bounded supplementary limits and background Gemma policy.

    Output:
        dict[str, Any]: Module 11 status snapshot.

    Edge Cases Considered:
        - Never exposes API keys.
    """
    return {
        "max_supplementary_rounds": _SERVICE.config.max_supplementary_rounds,
        "supplementary_search_budget": _SERVICE.config.supplementary_search_budget,
        "additional_background_gemma_calls": 0,
    }


@router.post("/plan", response_model=PersonalizedCurriculumPlan)
async def build_curriculum_endpoint(req: BuildCurriculumRequest) -> PersonalizedCurriculumPlan:
    """
    Input:
        req (BuildCurriculumRequest): Module 10 discovery output and version tags.

    Processing:
        1. Delegate to `CurriculumPlanningService.build_curriculum_plan()`.

    Output:
        PersonalizedCurriculumPlan: Grounded curriculum plan for Module 12.

    Edge Cases Considered:
        - Never executes real-time verification or generates numerical loss functions.
    """
    return await _SERVICE.build_curriculum_plan(
        discovery_result=req.discovery_result,
        curriculum_version=req.curriculum_version,
        resource_collection_version=req.resource_collection_version,
    )


@router.get("/plans/{curriculum_id}", response_model=PersonalizedCurriculumPlan)
async def get_curriculum_plan(curriculum_id: str, learner_id: str) -> PersonalizedCurriculumPlan:
    """
    Input:
        curriculum_id (str): Curriculum identifier.
        learner_id (str): Requesting authenticated learner identifier.

    Processing:
        1. Enforce strict learner ownership lookup in `CurriculumRepository`.

    Output:
        PersonalizedCurriculumPlan: Stored curriculum plan.

    Edge Cases Considered:
        - Returns HTTP 404 on unknown ID or cross-learner access.
    """
    plan = _SERVICE.repository.get_for_learner(curriculum_id, learner_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Curriculum plan not found for learner.")
    return plan
