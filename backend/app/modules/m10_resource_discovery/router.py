"""FastAPI routes exposing Module 10 goal understanding and autonomous resource discovery."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.modules.m10_resource_discovery.schemas import (
    LearningGoal,
    ProviderCapabilityMetadata,
    ResourceDiscoveryResult,
)
from backend.app.modules.m10_resource_discovery.service import ResourceDiscoveryService

router = APIRouter(prefix="/api/v1/m10", tags=["Module 10 - Resource Discovery"])

_SERVICE = ResourceDiscoveryService()


class DiscoverResourcesRequest(BaseModel):
    """Payload requesting goal parsing and optional resource discovery."""

    learner_id: str
    raw_goal: str
    user_provided_resource_ids: list[str] = Field(default_factory=list)
    request_extra_search: bool = False
    learner_context: dict[str, Any] | None = None
    excluded_resource_ids: list[str] = Field(default_factory=list)


class SupplementaryDiscoveryRequest(BaseModel):
    """Payload used by Modules 11/12 to request targeted gap-filling resources."""

    learning_goal: LearningGoal
    missing_competencies: list[str] = Field(default_factory=list)
    missing_evidence_requirements: list[str] = Field(default_factory=list)
    excluded_resource_ids: list[str] = Field(default_factory=list)
    search_budget: int | None = None


@router.get("/status")
async def get_discovery_status() -> dict[str, Any]:
    """
    Input:
        None.

    Processing:
        1. Return active feature flags and budget defaults without exposing secrets.

    Output:
        dict[str, Any]: Module 10 runtime status snapshot.

    Edge Cases Considered:
        - Confirms both flags default to `false`.
    """
    cfg = _SERVICE.config
    return {
        "learning_experience_compiler_enabled": cfg.learning_experience_compiler_enabled,
        "autonomous_resource_discovery_enabled": cfg.autonomous_resource_discovery_enabled,
        "max_queries": cfg.max_queries,
        "max_retries": cfg.max_retries,
        "request_timeout_seconds": cfg.request_timeout_seconds,
        "max_provider_requests": cfg.max_provider_requests,
        "cache_ttl_seconds": cfg.cache_ttl_seconds,
        "additional_background_gemma_calls": 0,
    }


@router.get("/providers", response_model=list[ProviderCapabilityMetadata])
async def list_search_providers() -> list[ProviderCapabilityMetadata]:
    """
    Input:
        None.

    Processing:
        1. Return capability metadata and configuration state for registered providers.

    Output:
        list[ProviderCapabilityMetadata]: Provider descriptors.

    Edge Cases Considered:
        - Reports unconfigured providers honestly as `is_configured=False`.
    """
    return [p.get_capabilities() for p in _SERVICE.providers]


@router.post("/discover", response_model=ResourceDiscoveryResult)
async def discover_resources_endpoint(req: DiscoverResourcesRequest) -> ResourceDiscoveryResult:
    """
    Input:
        req (DiscoverResourcesRequest): Learner ID, raw goal, and optional resources.

    Processing:
        1. Delegate to `ResourceDiscoveryService.discover_resources()`.

    Output:
        ResourceDiscoveryResult: Parsed goal, plan, candidates, rejections, and status.

    Edge Cases Considered:
        - Returns `BLOCKED` cleanly when feature flags are disabled or goal is unsafe.
    """
    return await _SERVICE.discover_resources(
        learner_id=req.learner_id,
        raw_goal=req.raw_goal,
        user_provided_resource_ids=req.user_provided_resource_ids,
        request_extra_search=req.request_extra_search,
        learner_context=req.learner_context,
        excluded_resource_ids=req.excluded_resource_ids,
    )


@router.post("/discover-supplementary", response_model=ResourceDiscoveryResult)
async def discover_supplementary_endpoint(
    req: SupplementaryDiscoveryRequest,
) -> ResourceDiscoveryResult:
    """
    Input:
        req (SupplementaryDiscoveryRequest): Parsed goal and identified coverage gaps.

    Processing:
        1. Delegate to `ResourceDiscoveryService.discover_supplementary_resources()`.

    Output:
        ResourceDiscoveryResult: Targeted HYBRID supplementary candidates.

    Edge Cases Considered:
        - Enforces feature flags and excludes already-acquired resources.
    """
    return await _SERVICE.discover_supplementary_resources(
        learning_goal=req.learning_goal,
        missing_competencies=req.missing_competencies,
        missing_evidence_requirements=req.missing_evidence_requirements,
        excluded_resource_ids=req.excluded_resource_ids,
        search_budget=req.search_budget,
    )


@router.get("/results/{discovery_id}", response_model=ResourceDiscoveryResult)
async def get_discovery_result(discovery_id: str, learner_id: str) -> ResourceDiscoveryResult:
    """
    Input:
        discovery_id (str): Discovery run identifier.
        learner_id (str): Requesting authenticated learner identifier.

    Processing:
        1. Lookup result with strict learner ownership check.

    Output:
        ResourceDiscoveryResult: Stored discovery result.

    Edge Cases Considered:
        - Returns HTTP 404 for unknown IDs or cross-learner access attempts.
    """
    found = _SERVICE.repository.get_for_learner(discovery_id, learner_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Discovery result not found for learner.")
    return found
