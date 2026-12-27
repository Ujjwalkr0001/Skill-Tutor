"""Configuration and budgets for Module 11 evaluation, competencies, and curriculum."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class CurriculumPlanningConfig(BaseModel):
    """Runtime settings for bounded Module 11 / 11.1 evaluation and ingestion."""

    source_grounded_curriculum_enabled: bool = False
    semantic_resource_ranking_enabled: bool = False
    sarvam_embeddings_enabled: bool = False
    source_grounded_graphrag_enabled: bool = False
    durable_curriculum_persistence_enabled: bool = False
    max_supplementary_rounds: int = Field(default=2, ge=0, le=5)
    supplementary_search_budget: int = Field(default=6, ge=1, le=30)
    min_acceptable_reliability: float = Field(default=0.35, ge=0.0, le=1.0)
    min_acceptable_relevance: float = Field(default=0.35, ge=0.0, le=1.0)
    review_band_low: float = Field(default=0.25, ge=0.0, le=1.0)
    max_resources_per_plan: int = Field(default=12, ge=1, le=50)
    max_acquisition_bytes: int = Field(default=2_097_152, ge=1024, le=10_485_760)
    acquisition_timeout_seconds: float = Field(default=8.0, gt=0.0, le=30.0)
    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai/v2"
    sarvam_text_model: str = "sarvam-105b-conversations"
    request_timeout_seconds: float = Field(default=20.0, gt=0.0, le=60.0)


def _env_bool(name: str, default: bool = False) -> bool:
    """
    Input:
        name (str): Environment variable name.
        default (bool): Fallback value when unset.

    Processing:
        1. Parse standard truthy strings case-insensitively.

    Output:
        bool: Parsed flag value.

    Edge Cases Considered:
        - Returns `default` when env variable is absent or blank.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_curriculum_planning_config() -> CurriculumPlanningConfig:
    """
    Input:
        None (reads optional environment variables with safe defaults).

    Processing:
        1. Load disabled-by-default M11.1 flags (`SOURCE_GROUNDED_CURRICULUM_ENABLED`,
           `SEMANTIC_RESOURCE_RANKING_ENABLED`).
        2. Load bounded supplementary round limits and existing Sarvam text LLM credentials.

    Output:
        CurriculumPlanningConfig: Validated immutable settings.

    Edge Cases Considered:
        - Safe defaults apply when optional env variables are missing or malformed.
    """
    try:
        max_rounds = int(os.getenv("M11_MAX_SUPPLEMENTARY_ROUNDS", "2").strip())
    except ValueError:
        max_rounds = 2
    try:
        sup_budget = int(os.getenv("M11_SUPPLEMENTARY_SEARCH_BUDGET", "6").strip())
    except ValueError:
        sup_budget = 6
    return CurriculumPlanningConfig(
        source_grounded_curriculum_enabled=_env_bool(
            "SOURCE_GROUNDED_CURRICULUM_ENABLED", False
        ),
        semantic_resource_ranking_enabled=_env_bool(
            "SEMANTIC_RESOURCE_RANKING_ENABLED", False
        ),
        sarvam_embeddings_enabled=_env_bool("SARVAM_EMBEDDINGS_ENABLED", False),
        source_grounded_graphrag_enabled=_env_bool(
            "SOURCE_GROUNDED_GRAPHRAG_ENABLED", False
        ),
        durable_curriculum_persistence_enabled=_env_bool(
            "DURABLE_CURRICULUM_PERSISTENCE_ENABLED", False
        ),
        max_supplementary_rounds=max(0, min(5, max_rounds)),
        supplementary_search_budget=max(1, min(30, sup_budget)),
        sarvam_api_key=os.getenv("SARVAM_API_KEY", "").strip(),
        sarvam_base_url=os.getenv(
            "SARVAM_TOKEN_FACTORY_BASE_URL", "https://api.sarvam.ai/v2"
        ).strip(),
        sarvam_text_model=os.getenv(
            "SARVAM_TEXT_MODEL", "sarvam-105b-conversations"
        ).strip(),
    )
