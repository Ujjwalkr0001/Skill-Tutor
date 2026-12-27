"""Configuration and strict API credit guardrails for Module 7.11."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScreenUnderstandingConfig(BaseModel):
    """Verified Sarvam Token Factory settings and strict on-demand Gemma policy limits."""

    sarvam_token_factory_base_url: str = "https://api.sarvam.ai/v2"
    sarvam_vision_model: str = "gemma4"
    sarvam_text_model: str = "sarvam-105b-conversations"

    # Non-negotiable on-demand inference guardrails
    gemma_trigger_mode: str = "END_OF_UTTERANCE"
    gemma_background_inference_enabled: bool = False
    gemma_max_images_per_request: int = Field(default=1, ge=1, le=1)
    gemma_max_requests_per_utterance: int = Field(default=1, ge=1, le=1)
    gemma_auto_retry_enabled: bool = False
    gemma_visual_cache_enabled: bool = True

    gemma_max_requests_per_session: int = Field(default=30, ge=0, le=1000)
    gemma_max_requests_per_day: int = Field(default=100, ge=0, le=10000)

    # Freshness & image payload settings
    frame_fresh_window_seconds: float = Field(default=10.0, ge=0.5, le=120.0)
    gemma_timeout_seconds: float = Field(default=12.0, ge=1.0, le=60.0)
    gemma_max_output_tokens: int = Field(default=220, ge=32, le=1024)
    gemma_max_image_width: int = Field(default=1024, ge=320, le=1920)
    gemma_jpeg_quality: int = Field(default=78, ge=40, le=95)
