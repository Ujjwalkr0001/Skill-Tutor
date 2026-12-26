"""Registry of available extraction and perception capabilities."""

from __future__ import annotations

import importlib.util
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class CapabilityInfo:
    """Metadata describing one registered ingestion/perception capability."""

    name: str
    available: bool
    provider: str
    requires_gpu: bool = False
    note: str = ""


def _module_installed(module_name: str) -> bool:
    """
    Input:
        module_name (str):
            Python import name to probe without importing or loading weights.

    Processing:
        1. Call `importlib.util.find_spec(module_name)`.

    Output:
        bool:
            True if the package is installed, False otherwise.

    Edge Cases Considered:
        - Performs zero heavy imports or model weight downloads at startup.
    """
    return importlib.util.find_spec(module_name) is not None


def build_capability_registry() -> dict[str, CapabilityInfo]:
    """
    Input:
        None.

    Processing:
        1. Probe local tools (`ffmpeg`, `ffprobe`) and optional Python libraries
           lazily using `find_spec()`.
        2. Build a mapping of capability identifiers to CapabilityInfo objects.

    Output:
        dict[str, CapabilityInfo]:
            Registry of all known Module 4 extraction and perception capabilities.

    Edge Cases Considered:
        - Never downloads large model weights or imports heavy ML frameworks eagerly.
    """
    has_ffmpeg = shutil.which("ffmpeg") is not None
    has_fitz = _module_installed("fitz")
    has_pypdf = _module_installed("pypdf")
    has_cv2 = _module_installed("cv2")
    has_yolo = _module_installed("ultralytics")
    has_mediapipe = _module_installed("mediapipe")

    return {
        "text_extraction": CapabilityInfo("text_extraction", True, "builtin_text"),
        "markdown_extraction": CapabilityInfo("markdown_extraction", True, "builtin_markdown"),
        "pdf_text_extraction": CapabilityInfo(
            "pdf_text_extraction",
            has_fitz or has_pypdf,
            "pymupdf" if has_fitz else ("pypdf" if has_pypdf else "unavailable"),
            note="Install pymupdf for native PDF parsing." if not (has_fitz or has_pypdf) else "",
        ),
        "image_preprocessing": CapabilityInfo("image_preprocessing", True, "pillow"),
        "ocr": CapabilityInfo("ocr", True, "provider_interface_or_mock"),
        "screen_ocr": CapabilityInfo("screen_ocr", True, "provider_interface_or_mock"),
        "screen_context_analysis": CapabilityInfo(
            "screen_context_analysis", True, "provider_interface_or_mock"
        ),
        "visual_description": CapabilityInfo(
            "visual_description", True, "provider_interface_or_mock"
        ),
        "audio_extraction": CapabilityInfo(
            "audio_extraction", has_ffmpeg, "ffmpeg" if has_ffmpeg else "unavailable"
        ),
        "audio_transcription": CapabilityInfo(
            "audio_transcription", True, "provider_interface_or_mock"
        ),
        "reference_frame_extraction": CapabilityInfo(
            "reference_frame_extraction",
            has_ffmpeg or has_cv2,
            "ffmpeg" if has_ffmpeg else ("opencv" if has_cv2 else "unavailable"),
        ),
        "object_detection": CapabilityInfo(
            "object_detection",
            has_yolo,
            "yolo" if has_yolo else "unavailable",
            note="Optional; never auto-downloaded." if not has_yolo else "",
        ),
        "hand_landmarks": CapabilityInfo(
            "hand_landmarks",
            has_mediapipe,
            "mediapipe" if has_mediapipe else "unavailable",
            note="Optional; never auto-downloaded." if not has_mediapipe else "",
        ),
        "pose_landmarks": CapabilityInfo(
            "pose_landmarks",
            has_mediapipe,
            "mediapipe" if has_mediapipe else "unavailable",
        ),
        "segmentation": CapabilityInfo(
            "segmentation",
            has_cv2,
            "opencv" if has_cv2 else "unavailable",
        ),
        "spatial_feature_extraction": CapabilityInfo(
            "spatial_feature_extraction", True, "builtin_geometry"
        ),
        "temporal_feature_extraction": CapabilityInfo(
            "temporal_feature_extraction", True, "builtin_temporal"
        ),
        "website_extraction": CapabilityInfo("website_extraction", True, "httpx_html_parser"),
    }
