"""Shared offline/live perception provider interfaces for Modules 4 and 12."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from backend.app.modules.m04_ingestion.schemas import (
    DetectedObject,
    LandmarkDetection,
    OCRBlock,
)


@runtime_checkable
class ObjectDetectionProvider(Protocol):
    """Interface for lightweight object detection shared by offline and live frames."""

    def detect_objects(self, image_path: Path, frame_id: str) -> list[DetectedObject]:
        """
        Input:
            image_path (Path):
                Local path to the image frame.
            frame_id (str):
                Stable identifier of the frame being analyzed.

        Processing:
            1. Run object detection and return structured bounding boxes.

        Output:
            list[DetectedObject]:
                Detected objects with coordinate space and model metadata.

        Edge Cases Considered:
            - Returns an empty list if no supported objects are detected.
        """
        ...


@runtime_checkable
class LandmarkProvider(Protocol):
    """Interface for optional hand and body pose landmark extraction."""

    def extract_landmarks(self, image_path: Path, frame_id: str) -> list[LandmarkDetection]:
        """
        Input:
            image_path (Path):
                Local path to the image frame.
            frame_id (str):
                Frame identifier for provenance tracking.

        Processing:
            1. Extract supported hand or body landmarks.

        Output:
            list[LandmarkDetection]:
                Detected landmark sets with visibility metadata.

        Edge Cases Considered:
            - Returns empty list when no landmarks are visible.
        """
        ...


@runtime_checkable
class OCRBlockProvider(Protocol):
    """Interface for OCR text extraction preserving bounding boxes and confidence."""

    def extract_visible_text(self, image_path: Path) -> list[OCRBlock]:
        """
        Input:
            image_path (Path):
                Local path to the image or frame.

        Processing:
            1. Extract original-language visible text blocks and optional boxes.

        Output:
            list[OCRBlock]:
                Ordered visible text blocks with optional confidence scores.

        Edge Cases Considered:
            - Preserves `confidence=None` when provider omits confidence scores.
        """
        ...
