"""Module 7.9 — Adaptive Multimodal Perception and Incremental OCR Optimization."""

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import (
    ExecutionPriority,
    FreshnessStatus,
    PerceptionCapability,
    QuestionDependency,
    SourceType,
)
from backend.app.modules.m07_9_perception.service import AdaptivePerceptionService

__all__ = [
    "AdaptivePerceptionService",
    "ExecutionPriority",
    "FreshnessStatus",
    "PerceptionCapability",
    "PerceptionConfig",
    "QuestionDependency",
    "SourceType",
]
