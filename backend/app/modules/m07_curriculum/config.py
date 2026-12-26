"""Configurable heuristics and bounds for Module 07 curriculum planning."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CurriculumConfig(BaseModel):
    """Explicit configuration parameters controlling curriculum generation and pacing."""

    default_daily_minutes: int = Field(default=30, ge=5, le=480)
    default_lesson_minutes: int = Field(default=15, ge=5, le=90)
    max_lessons_per_module: int = Field(default=6, ge=1, le=20)
    max_steps_per_task: int = Field(default=10, ge=1, le=30)
    struggle_mistake_threshold: int = Field(default=3, ge=1, le=20)
    slow_completion_ratio: float = Field(default=1.4, gt=1.0, le=5.0)
    fast_completion_ratio: float = Field(default=0.7, gt=0.1, lt=1.0)
    mastery_fading_confidence_threshold: float = Field(default=0.8, ge=0.5, le=1.0)
    processing_version: str = Field(default="m07-v1.0.0")
