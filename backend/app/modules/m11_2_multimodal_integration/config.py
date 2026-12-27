"""Configuration and disabled-by-default feature flag for Module 11.2 integration."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class MultimodalIntegrationConfig(BaseModel):
    """Safety limits and feature flag for Module 11.2 multimodal integration."""

    multimodal_resource_integration_enabled: bool = False
    max_media_bytes: int = Field(default=10_485_760, ge=1024, le=104_857_600)
    max_video_duration_seconds: float = Field(default=180.0, gt=0.0, le=1800.0)
    request_timeout_seconds: float = Field(default=15.0, gt=0.0, le=60.0)
    storage_root: str = "data/m11_2_storage"


def load_multimodal_integration_config() -> MultimodalIntegrationConfig:
    """
    Input:
        None (reads optional environment variables with safe defaults).

    Processing:
        1. Parse `MULTIMODAL_RESOURCE_INTEGRATION_ENABLED` (default `false`).
        2. Load bounded byte and video duration limits.

    Output:
        MultimodalIntegrationConfig: Validated immutable configuration.

    Edge Cases Considered:
        - Never enables integration automatically without explicit opt-in.
    """
    raw_flag = os.getenv("MULTIMODAL_RESOURCE_INTEGRATION_ENABLED", "false").strip().lower()
    enabled = raw_flag in {"1", "true", "yes", "on"}
    try:
        max_bytes = int(os.getenv("M11_2_MAX_MEDIA_BYTES", "10485760").strip())
    except ValueError:
        max_bytes = 10_485_760
    try:
        max_dur = float(os.getenv("M11_2_MAX_VIDEO_DURATION_SECONDS", "180.0").strip())
    except ValueError:
        max_dur = 180.0
    return MultimodalIntegrationConfig(
        multimodal_resource_integration_enabled=enabled,
        max_media_bytes=max(1024, min(104_857_600, max_bytes)),
        max_video_duration_seconds=max(1.0, min(1800.0, max_dur)),
    )
