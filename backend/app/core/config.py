"""Typed application configuration management using Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.app.core.exceptions import ConfigurationError

EnvironmentType = Literal["development", "staging", "production", "test"]
LogLevelType = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
ProviderType = Literal["mock", "sarvam", "local"]
VectorStoreProviderType = Literal["mock", "faiss", "pgvector"]
VectorDistanceMetricType = Literal["cosine", "dot", "euclid"]


class AppSettings(BaseSettings):
    """Validated application configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="HunarVerse AI", min_length=1)
    app_version: str = Field(default="0.1.0", min_length=1)
    environment: EnvironmentType = Field(default="development")
    debug: bool = Field(default=False)
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevelType = Field(default="INFO")

    ai_provider: ProviderType = Field(default="mock")
    mock_mode: bool = Field(default=True)
    sarvam_api_key: SecretStr | None = Field(default=None)
    default_teaching_language: str = Field(default="en-IN", min_length=2)
    sarvam_text_model: str = Field(default="sarvam-105b-conversations", min_length=1)
    sarvam_stt_model: str = Field(default="saaras:v4", min_length=1)
    sarvam_tts_model: str = Field(default="bulbul:v4-flash", min_length=1)
    sarvam_tts_speaker: str = Field(default="shubh_enhi_ads", min_length=1)

    external_request_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=10)
    retry_backoff_seconds: float = Field(default=0.5, ge=0.0, le=60.0)

    # Module 2: PostgreSQL & Authentication settings
    database_url: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("POSTGRES_DSN", "DATABASE_URL"),
    )
    test_database_url: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("TEST_POSTGRES_DSN", "TEST_DATABASE_URL"),
    )
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("dev-only-change-me-in-env-min-32-chars!!"),
    )
    jwt_algorithm: str = Field(default="HS256", min_length=1)
    access_token_expire_minutes: int = Field(default=60, ge=5, le=10080)

    # Module 3: Storage, upload limits, and YouTube acquisition policy
    storage_root_dir: str = Field(default="data", min_length=1)
    max_pdf_size_mb: int = Field(default=50, ge=1, le=500)
    max_image_size_mb: int = Field(default=15, ge=1, le=100)
    max_audio_size_mb: int = Field(default=100, ge=1, le=1000)
    max_video_size_mb: int = Field(default=250, ge=1, le=2000)
    max_text_size_mb: int = Field(default=5, ge=1, le=50)
    ffprobe_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)

    youtube_media_acquisition_enabled: bool = Field(default=False)
    youtube_max_download_duration_seconds: int = Field(default=1200, ge=1, le=14400)
    youtube_max_download_size_mb: int = Field(default=150, ge=1, le=2000)
    youtube_preferred_max_resolution: int = Field(default=720, ge=240, le=2160)
    video_dense_sampling_max_duration_seconds: int = Field(default=300, ge=1, le=3600)
    video_segmented_processing_threshold_seconds: int = Field(default=1200, ge=60, le=14400)
    max_concurrent_acquisitions: int = Field(default=2, ge=1, le=16)
    acquisition_worker_lease_seconds: int = Field(default=300, ge=30, le=3600)
    acquisition_max_retries: int = Field(default=3, ge=0, le=10)

    # Module 6: Neo4j Procedural Knowledge Graph settings
    neo4j_uri: str | None = Field(default=None)
    neo4j_username: str | None = Field(default=None)
    neo4j_password: SecretStr | None = Field(default=None)
    neo4j_database: str = Field(default="neo4j", min_length=1)

    # Module 7: Configurable Vector Store & Neon PostgreSQL pgvector settings
    vector_store_provider: VectorStoreProviderType = Field(default="mock")
    vector_collection_prefix: str = Field(default="hunarverse", min_length=1)
    vector_distance_metric: VectorDistanceMetricType = Field(default="cosine")
    vector_upsert_batch_size: int = Field(default=64, ge=1, le=1000)
    vector_query_timeout_seconds: float = Field(default=5.0, gt=0.0, le=120.0)
    vector_max_retries: int = Field(default=2, ge=0, le=10)
    vector_fallback_enabled: bool = Field(default=False)

    @field_validator("environment", mode="before")
    @classmethod
    def normalize_environment(cls, value: str) -> str:
        """
        Input:
            value (str):
                Raw environment name from environment variable or default.

        Processing:
            1. If value is a string, strip surrounding whitespace and lowercase it.
            2. Return the normalized string for Literal validation.

        Output:
            str:
                Normalized environment string.

        Edge Cases Considered:
            - Handles mixed-case values such as 'Development' or ' PRODUCTION '.
        """
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """
        Input:
            value (str):
                Raw logging level string.

        Processing:
            1. If value is a string, strip surrounding whitespace and uppercase it.
            2. Return the normalized string for Literal validation.

        Output:
            str:
                Normalized uppercase log level string.

        Edge Cases Considered:
            - Handles lowercase values such as 'info' or ' debug '.
        """
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("ai_provider", mode="before")
    @classmethod
    def normalize_ai_provider(cls, value: str) -> str:
        """
        Input:
            value (str):
                Raw AI provider identifier.

        Processing:
            1. If value is a string, strip surrounding whitespace and lowercase it.
            2. Return the normalized string for Literal validation.

        Output:
            str:
                Normalized lowercase provider name.

        Edge Cases Considered:
            - Handles mixed-case provider names such as 'Sarvam' or ' MOCK '.
        """
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("vector_store_provider", mode="before")
    @classmethod
    def normalize_vector_store_provider(cls, value: str) -> str:
        """
        Input:
            value (str):
                Raw vector store provider name from environment or defaults.

        Processing:
            1. If value is a string, strip surrounding whitespace and lowercase it.
            2. Return normalized provider identifier for Literal validation.

        Output:
            str:
                Normalized lowercase vector store provider name.

        Edge Cases Considered:
            - Handles mixed-case values such as 'PgVector' or ' FAISS '.
        """
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("vector_distance_metric", mode="before")
    @classmethod
    def normalize_vector_distance_metric(cls, value: str) -> str:
        """
        Input:
            value (str):
                Raw distance metric name from environment or defaults.

        Processing:
            1. If value is a string, strip surrounding whitespace and lowercase it.
            2. Return normalized metric name for Literal validation.

        Output:
            str:
                Normalized lowercase distance metric name.

        Edge Cases Considered:
            - Handles mixed-case values such as 'Cosine' or ' DOT '.
        """
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator(
        "sarvam_api_key",
        "database_url",
        "test_database_url",
        "neo4j_uri",
        "neo4j_username",
        "neo4j_password",
        mode="before",
    )
    @classmethod
    def empty_string_to_none(cls, value: str | SecretStr | None) -> str | SecretStr | None:
        """
        Input:
            value (str | SecretStr | None):
                Raw secret value from .env or environment variables.

        Processing:
            1. Convert empty or whitespace-only string values to None.
            2. Return non-empty strings, SecretStr, or None unchanged.

        Output:
            str | SecretStr | None:
                Sanitized secret value or None.

        Edge Cases Considered:
            - Treats empty entries like `SARVAM_API_KEY=` or `POSTGRES_DSN=` as unset (None).
        """
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("jwt_secret_key", mode="before")
    @classmethod
    def default_empty_jwt_secret(cls, value: str | SecretStr | None) -> str | SecretStr:
        """
        Input:
            value (str | SecretStr | None):
                Raw JWT signing secret from environment or `.env`.

        Processing:
            1. If value is None or an empty/whitespace-only string, return the
               development placeholder secret so local mock startup succeeds.
            2. Otherwise return the supplied secret unchanged.

        Output:
            str | SecretStr:
                Non-empty JWT secret string or SecretStr.

        Edge Cases Considered:
            - Handles `JWT_SECRET_KEY=` in `.env` without crashing validation.
        """
        if value is None or (isinstance(value, str) and not value.strip()):
            return "dev-only-change-me-in-env-min-32-chars!!"
        return value


def load_settings() -> AppSettings:
    """
    Input:
        None.

    Processing:
        1. Instantiate AppSettings, which reads environment variables and `.env`.
        2. Catch Pydantic validation errors and wrap them in ConfigurationError.

    Output:
        AppSettings:
            Loaded and schema-validated application settings instance.

    Edge Cases Considered:
        - Converts raw Pydantic ValidationError into ConfigurationError without exposing secrets.
    """
    try:
        return AppSettings()
    except Exception as exc:
        raise ConfigurationError(
            message=f"Invalid application configuration: {exc}",
        ) from exc


def validate_configuration(settings: AppSettings) -> AppSettings:
    """
    Input:
        settings (AppSettings):
            Loaded application settings object to cross-validate.

    Processing:
        1. Verify that when `ai_provider` is 'sarvam' and `mock_mode` is False,
           a non-empty `sarvam_api_key` is configured.
        2. Verify that when `mock_mode` is True, `ai_provider` is compatible ('mock').
        3. Return the validated AppSettings object.

    Output:
        AppSettings:
            The validated AppSettings instance.

    Edge Cases Considered:
        - Allows startup without credentials when `mock_mode` is True and `ai_provider` is 'mock'.
        - Fails clearly with ConfigurationError when a real provider requires missing credentials.
        - Rejects ambiguous state where `mock_mode` is False but `ai_provider` is 'mock'.
    """
    if settings.ai_provider == "sarvam" and not settings.mock_mode:
        has_key = (
            settings.sarvam_api_key is not None
            and bool(settings.sarvam_api_key.get_secret_value().strip())
        )
        if not has_key:
            raise ConfigurationError(
                message="SARVAM_API_KEY is required when ai_provider='sarvam' and mock_mode=false.",
                details={"provider": "sarvam", "missing_setting": "SARVAM_API_KEY"},
            )

    if settings.ai_provider == "mock" and not settings.mock_mode:
        raise ConfigurationError(
            message="ai_provider='mock' requires mock_mode=true.",
            details={"provider": "mock", "mock_mode": "false"},
        )

    if settings.vector_store_provider == "pgvector":
        has_dsn = (
            settings.database_url is not None
            and bool(settings.database_url.get_secret_value().strip())
        )
        if not has_dsn:
            raise ConfigurationError(
                message="POSTGRES_DSN is required when vector_store_provider='pgvector'.",
                details={"provider": "pgvector", "missing_setting": "POSTGRES_DSN"},
            )

    if settings.environment == "production":
        jwt_val = settings.jwt_secret_key.get_secret_value()
        if jwt_val == "dev-only-change-me-in-env-min-32-chars!!" or len(jwt_val) < 32:
            raise ConfigurationError(
                message="A strong JWT_SECRET_KEY (32+ chars) is required in production.",
                details={"missing_setting": "JWT_SECRET_KEY"},
            )

    return settings


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """
    Input:
        None.

    Processing:
        1. Call load_settings() to read environment and `.env` values.
        2. Call validate_configuration() to enforce cross-field rules.
        3. Cache and return the validated AppSettings instance.

    Output:
        AppSettings:
            Cached, validated application settings.

    Edge Cases Considered:
        - Caching prevents repeated disk `.env` reads across requests.
        - Cache can be cleared in tests via `get_settings.cache_clear()`.
    """
    settings = load_settings()
    return validate_configuration(settings)
