"""Common API response and metadata schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    """Standardized API error response payload."""

    error_code: str = Field(..., description="Machine-readable error identifier.")
    message: str = Field(..., description="Safe human-readable error description.")
    request_id: str = Field(..., description="Correlation identifier for the request.")
    details: dict[str, str] | None = Field(
        default=None,
        description="Optional safe diagnostic details without secrets or stack traces.",
    )


class RootInfoResponse(BaseModel):
    """Response payload for the root service metadata endpoint."""

    name: str = Field(..., description="Application name.")
    version: str = Field(..., description="Application semantic version.")
    environment: str = Field(..., description="Active runtime environment.")
    status: str = Field(..., description="High-level service status.")
