"""Health and readiness endpoint response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DependencyStatus(BaseModel):
    """Readiness status for a single required runtime dependency."""

    name: str = Field(..., description="Name of the required dependency or subsystem.")
    ready: bool = Field(..., description="Whether the dependency is ready to serve traffic.")
    detail: str = Field(..., description="Safe status summary for the dependency.")


class HealthResponse(BaseModel):
    """Liveness probe response schema."""

    status: Literal["ok"] = Field(default="ok", description="Liveness status.")
    app_name: str = Field(..., description="Application name.")
    version: str = Field(..., description="Application version.")
    environment: str = Field(..., description="Runtime environment.")


class ReadinessResponse(BaseModel):
    """Readiness probe response schema reporting active dependencies."""

    status: Literal["ready", "not_ready"] = Field(
        ...,
        description="Overall readiness status based on required Module 1 dependencies.",
    )
    app_name: str = Field(..., description="Application name.")
    environment: str = Field(..., description="Runtime environment.")
    provider_mode: str = Field(..., description="Active AI provider mode.")
    dependencies: list[DependencyStatus] = Field(
        default_factory=list,
        description="List of checked required dependencies.",
    )
