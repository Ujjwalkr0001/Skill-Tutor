"""Configuration defaults for Module 4 multimodal ingestion and perception."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IngestionConfig(BaseModel):
    """Runtime configuration parameters controlling Module 4 extraction behavior."""

    processing_version: str = Field(default="m04-v1.0.0")
    max_image_dimension: int = Field(default=1920, ge=128, le=8192)
    min_sharpness_score: float = Field(default=15.0, ge=0.0)
    fixed_sample_interval_seconds: float = Field(default=5.0, gt=0.0)
    dense_sample_interval_seconds: float = Field(default=1.0, gt=0.0)
    max_reference_frames: int = Field(default=120, ge=1, le=2000)
    audio_chunk_seconds: int = Field(default=60, ge=5, le=600)
    ffmpeg_timeout_seconds: float = Field(default=60.0, gt=0.0, le=600.0)
    enable_optional_yolo: bool = Field(default=False)
    enable_optional_mediapipe: bool = Field(default=False)
    enable_optional_segmentation: bool = Field(default=False)
    enable_ocr: bool = Field(default=True)
    enable_vision_analyzer: bool = Field(default=True)
    enable_llm_planning: bool = Field(default=False)
