"""Configuration and feature flags for Module 09 additive skill generalization."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field

from backend.app.modules.m09_skill_generalization.enums import ExecutionMode


class GeneralizationConfig(BaseModel):
    """Runtime feature flags and safety limits protecting the existing baseline."""

    dynamic_skill_generalization_enabled: bool = False
    execution_mode: ExecutionMode = ExecutionMode.EXISTING
    shadow_cloud_calls_enabled: bool = False
    max_operations: int = Field(default=16, ge=1, le=64)
    max_image_side: int = Field(default=1280, ge=128, le=4096)
    max_pipeline_timeout_ms: float = Field(default=2000.0, gt=0.0, le=30000.0)
    max_temporal_history: int = Field(default=30, ge=1, le=300)


def load_generalization_config() -> GeneralizationConfig:
    """
    Input:
        None (reads optional environment variables with safe defaults).

    Processing:
        1. Parse `DYNAMIC_SKILL_GENERALIZATION_ENABLED` (default `false`).
        2. Parse `GENERALIZATION_EXECUTION_MODE` (default `existing`).
        3. Enforce zero background cloud calls in shadow mode unless explicitly enabled.

    Output:
        GeneralizationConfig: Validated immutable runtime configuration.

    Edge Cases Considered:
        - Invalid mode strings fall back safely to `ExecutionMode.EXISTING`.
        - Never enables dynamic routing automatically without explicit opt-in.
    """
    raw_enabled = os.getenv("DYNAMIC_SKILL_GENERALIZATION_ENABLED", "false").strip().lower()
    enabled = raw_enabled in {"1", "true", "yes", "on"}
    raw_mode = os.getenv("GENERALIZATION_EXECUTION_MODE", "existing").strip().lower()
    try:
        mode = ExecutionMode(raw_mode)
    except ValueError:
        mode = ExecutionMode.EXISTING
    if not enabled:
        mode = ExecutionMode.EXISTING

    shadow_cloud = (
        os.getenv("GENERALIZATION_SHADOW_CLOUD_CALLS_ENABLED", "false").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    max_ops = int(os.getenv("GENERALIZATION_MAX_OPERATIONS", "16"))
    max_side = int(os.getenv("GENERALIZATION_MAX_IMAGE_SIDE", "1280"))
    return GeneralizationConfig(
        dynamic_skill_generalization_enabled=enabled,
        execution_mode=mode,
        shadow_cloud_calls_enabled=shadow_cloud,
        max_operations=max(1, min(64, max_ops)),
        max_image_side=max(128, min(4096, max_side)),
    )
