"""Configuration, feature flags, and safety budgets for Module 10 resource discovery."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class DiscoveryConfig(BaseModel):
    """Configurable feature flags and bounded search budgets for Module 10."""

    learning_experience_compiler_enabled: bool = False
    autonomous_resource_discovery_enabled: bool = False
    max_queries: int = Field(default=8, ge=1, le=32)
    max_retries: int = Field(default=2, ge=0, le=5)
    request_timeout_seconds: float = Field(default=10.0, gt=0.0, le=60.0)
    max_provider_requests: int = Field(default=30, ge=1, le=200)
    cache_ttl_seconds: int = Field(default=86400, ge=0, le=604800)
    max_concurrency: int = Field(default=4, ge=1, le=16)
    max_results_per_query: int = Field(default=6, ge=1, le=20)
    max_url_length: int = Field(default=2048, ge=128, le=8192)
    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai/v2"
    sarvam_text_model: str = "sarvam-105b-conversations"
    tavily_api_key: str = ""
    youtube_api_key: str = ""


def _env_bool(name: str, default: bool = False) -> bool:
    """
    Input:
        name (str): Environment variable name.
        default (bool): Fallback value when unset.

    Processing:
        1. Parse common truthy strings (`1`, `true`, `yes`, `on`) case-insensitively.

    Output:
        bool: Parsed boolean value.

    Edge Cases Considered:
        - Empty or unset variables return `default` safely.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_discovery_config() -> DiscoveryConfig:
    """
    Input:
        None (reads optional environment variables with safe defaults).

    Processing:
        1. Load disabled-by-default compiler/discovery feature flags.
        2. Load configurable limits (`8` queries, `2` retries, `10s` timeout,
           `30` provider requests, `24h` cache TTL).
        3. Load optional API keys without printing or logging secret values.

    Output:
        DiscoveryConfig: Validated immutable configuration object.

    Edge Cases Considered:
        - Falls back to safe defaults on malformed numeric environment variables.
    """

    def _safe_int(key: str, default: int) -> int:
        """
        Input:
            key (str): Environment variable name.
            default (int): Fallback integer.

        Processing:
            1. Parse stripped env value as `int`, returning `default` on `ValueError`.

        Output:
            int: Parsed or fallback integer value.

        Edge Cases Considered:
            - Handles missing or non-numeric env values safely.
        """
        try:
            return int(os.getenv(key, str(default)).strip())
        except ValueError:
            return default

    def _safe_float(key: str, default: float) -> float:
        """
        Input:
            key (str): Environment variable name.
            default (float): Fallback float.

        Processing:
            1. Parse stripped env value as `float`, returning `default` on `ValueError`.

        Output:
            float: Parsed or fallback float value.

        Edge Cases Considered:
            - Handles missing or non-numeric env values safely.
        """
        try:
            return float(os.getenv(key, str(default)).strip())
        except ValueError:
            return default

    return DiscoveryConfig(
        learning_experience_compiler_enabled=_env_bool(
            "LEARNING_EXPERIENCE_COMPILER_ENABLED", False
        ),
        autonomous_resource_discovery_enabled=_env_bool(
            "AUTONOMOUS_RESOURCE_DISCOVERY_ENABLED", False
        ),
        max_queries=max(1, min(32, _safe_int("DISCOVERY_MAX_QUERIES", 8))),
        max_retries=max(0, min(5, _safe_int("DISCOVERY_MAX_RETRIES", 2))),
        request_timeout_seconds=max(
            0.5, min(60.0, _safe_float("DISCOVERY_REQUEST_TIMEOUT_SECONDS", 10.0))
        ),
        max_provider_requests=max(1, min(200, _safe_int("DISCOVERY_MAX_PROVIDER_REQUESTS", 30))),
        cache_ttl_seconds=max(0, min(604800, _safe_int("DISCOVERY_CACHE_TTL_SECONDS", 86400))),
        max_concurrency=max(1, min(16, _safe_int("DISCOVERY_MAX_CONCURRENCY", 4))),
        max_results_per_query=max(1, min(20, _safe_int("DISCOVERY_MAX_RESULTS_PER_QUERY", 6))),
        sarvam_api_key=os.getenv("SARVAM_API_KEY", "").strip(),
        sarvam_base_url=os.getenv(
            "SARVAM_TOKEN_FACTORY_BASE_URL", "https://api.sarvam.ai/v2"
        ).strip(),
        sarvam_text_model=os.getenv(
            "SARVAM_TEXT_MODEL", "sarvam-105b-conversations"
        ).strip(),
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        youtube_api_key=os.getenv("YOUTUBE_API_KEY", "").strip(),
    )
