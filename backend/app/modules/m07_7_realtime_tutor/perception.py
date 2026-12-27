"""Universal media adapters, capability selector, adaptive sampler, and fast perception."""

from __future__ import annotations

import io
from typing import Protocol, runtime_checkable

import numpy as np
from PIL import Image

from backend.app.modules.m07_7_realtime_tutor.enums import MediaSourceType, SamplingMode
from backend.app.modules.m07_7_realtime_tutor.schemas import CapabilityDescriptor, VisualFrame


@runtime_checkable
class MediaSourceAdapter(Protocol):
    """Device-independent visual stream adapter (desktop, mobile, browser, camera, replay)."""

    source_id: str
    source_type: MediaSourceType

    async def next_frame(self) -> VisualFrame | None:
        """
        Input:
            None.

        Processing:
            1. Acquire next timestamped frame from the underlying media source.

        Output:
            VisualFrame | None:
                Normalized frame descriptor, or None if stream ended/paused.

        Edge Cases Considered:
            - Downstream engine never inspects OS accessibility APIs.
        """
        ...


class CapabilityRegistry:
    """Declares available perception capabilities and selects required tools per task."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Register genuinely available CPU-compatible capabilities and explicitly
               mark unavailable specialized vocational detectors.

        Output:
            None: Initializes CapabilityRegistry.

        Edge Cases Considered:
            - Never claims specialized embroidery/tool detection is available without models.
        """
        self._caps: dict[str, CapabilityDescriptor] = {
            "fast_frame_diff": CapabilityDescriptor(
                capability_id="fast_frame_diff",
                supported_input_types=[
                    MediaSourceType.DESKTOP_SCREEN,
                    MediaSourceType.BROWSER_SCREEN,
                    MediaSourceType.MOBILE_SCREEN,
                    MediaSourceType.CAMERA,
                    MediaSourceType.RECORDED_VIDEO,
                ],
                supported_feature_types=["MOTION", "VISUAL_CHANGE", "STABILITY"],
                output_schema="FastPerceptionSignal",
                estimated_latency_ms=10.0,
                hardware_requirements="CPU",
                provider="local-numpy-pillow",
                model_version="1.0.0",
                availability=True,
            ),
            "rapidocr_text": CapabilityDescriptor(
                capability_id="rapidocr_text",
                supported_input_types=[
                    MediaSourceType.DESKTOP_SCREEN,
                    MediaSourceType.BROWSER_SCREEN,
                    MediaSourceType.MOBILE_SCREEN,
                    MediaSourceType.RECORDED_VIDEO,
                ],
                supported_feature_types=["UI_STATE", "OCR_TEXT", "FORMULA_TEXT"],
                output_schema="UniversalObservedState",
                estimated_latency_ms=2500.0,
                hardware_requirements="CPU (ONNX Runtime)",
                provider="rapidocr-onnxruntime",
                model_version="1.4.4",
                availability=True,
            ),
            "camera_contour_geometry": CapabilityDescriptor(
                capability_id="camera_contour_geometry",
                supported_input_types=[MediaSourceType.CAMERA, MediaSourceType.RECORDED_VIDEO],
                supported_feature_types=["CONTOUR", "COLOR_REGION", "GEOMETRY"],
                output_schema="UniversalObservedState",
                estimated_latency_ms=35.0,
                hardware_requirements="CPU (OpenCV/NumPy)",
                provider="local-opencv",
                model_version="1.0.0",
                availability=True,
                limitations=["Suitable for simple shapes/color blocks; not stitch tension."],
            ),
            "specialized_embroidery_detector": CapabilityDescriptor(
                capability_id="specialized_embroidery_detector",
                supported_input_types=[MediaSourceType.CAMERA],
                supported_feature_types=["STITCH_QUALITY", "THREAD_TENSION"],
                output_schema="Unsupported",
                availability=False,
                provider="none",
                model_version="unavailable",
                limitations=["Requires custom fine-tuned vocational model not installed."],
            ),
        }

    def select_for_requirements(
        self,
        source_type: MediaSourceType,
        required_feature_types: list[str],
    ) -> tuple[list[CapabilityDescriptor], list[str]]:
        """
        Input:
            source_type (MediaSourceType):
                Active input stream category.
            required_feature_types (list[str]):
                Feature types requested by the current lesson step or ExpectedState.

        Processing:
            1. Match available capabilities supporting both `source_type` and each feature.
            2. Record explicit limitation strings for any unsupported feature.

        Output:
            tuple[list[CapabilityDescriptor], list[str]]:
                `(selected_capabilities, limitations)`.

        Edge Cases Considered:
            - Returns explicit limitation instead of silently faking unsupported features.
        """
        selected: list[CapabilityDescriptor] = []
        limitations: list[str] = []
        for feat in required_feature_types:
            match = next(
                (
                    cap
                    for cap in self._caps.values()
                    if cap.availability
                    and source_type in cap.supported_input_types
                    and feat in cap.supported_feature_types
                ),
                None,
            )
            if match is not None:
                if match not in selected:
                    selected.append(match)
            else:
                limitations.append(
                    f"No available perception capability for feature '{feat}' "
                    f"on {source_type.value}."
                )
        return selected, limitations


class AdaptiveFrameSampler:
    """Chooses sampling intervals dynamically based on motion, lifecycle, and staleness."""

    _INTERVALS: dict[SamplingMode, float] = {
        SamplingMode.IDLE: 2.5,
        SamplingMode.ACTIVE_MOTION: 0.4,
        SamplingMode.STABLE: 2.0,
        SamplingMode.RAPID_TRANSITION: 0.3,
        SamplingMode.COMPLETION_CHECK: 0.5,
        SamplingMode.AMBIGUOUS: 0.8,
    }

    def should_sample(
        self,
        mode: SamplingMode,
        last_semantic_ts: float,
        now_ts: float,
        motion_score: float,
        motion_threshold: float = 3.0,
    ) -> bool:
        """
        Input:
            mode (SamplingMode):
                Current adaptive sampling regime.
            last_semantic_ts (float):
                Timestamp of the last semantic perception run.
            now_ts (float):
                Current monotonic timestamp.
            motion_score (float):
                Fast-perception mean pixel difference score (0–255).
            motion_threshold (float):
                Threshold above which motion forces immediate sampling.

        Processing:
            1. Trigger immediately if `motion_score >= motion_threshold` and minimum
               cooldown elapsed.
            2. Otherwise trigger once the regime-specific periodic interval elapses.

        Output:
            bool:
                True if semantic perception should run on this frame.

        Edge Cases Considered:
            - Periodic fallback prevents missing subtle changes during IDLE periods.
        """
        elapsed = max(0.0, now_ts - last_semantic_ts)
        min_interval = self._INTERVALS[mode]
        if motion_score >= motion_threshold and elapsed >= 0.25:
            return True
        return elapsed >= min_interval


class FastPerceptionLayer:
    """Layer 1 continuous lightweight motion and visual-change detector (CPU-friendly)."""

    def __init__(self, sample_size: tuple[int, int] = (160, 90)) -> None:
        """
        Input:
            sample_size (tuple[int, int]):
                Downscaled grayscale resolution for sub-15ms motion calculation.

        Processing:
            1. Store sample dimensions and initialize per-session frame memory.

        Output:
            None: Initializes FastPerceptionLayer.

        Edge Cases Considered:
            - Never calls OCR or LLMs; purely acts as a fast actionness gate.
        """
        self._sample_size = sample_size
        self._prev: dict[str, np.ndarray] = {}

    def analyze_frame_bytes(self, session_id: str, image_bytes: bytes) -> dict[str, float | bool]:
        """
        Input:
            session_id (str):
                Session identifier tracking previous frame state.
            image_bytes (bytes):
                Raw encoded frame bytes.

        Processing:
            1. Decode image to grayscale and resize to `self._sample_size`.
            2. Compute mean absolute difference (`mad`) and changed-pixel fraction.
            3. Classify `visual_changed` and `motion_active`.

        Output:
            dict[str, float | bool]:
                Lightweight signal with `mad`, `changed_ratio`, `visual_changed`, `motion_active`.

        Edge Cases Considered:
            - First frame always triggers `visual_changed=True`.
        """
        img = Image.open(io.BytesIO(image_bytes)).convert("L").resize(
            self._sample_size, Image.Resampling.BILINEAR
        )
        curr = np.asarray(img, dtype=np.float32)
        prev = self._prev.get(session_id)
        self._prev[session_id] = curr
        if prev is None:
            return {
                "mad": 255.0,
                "changed_ratio": 1.0,
                "visual_changed": True,
                "motion_active": False,
            }
        diff = np.abs(curr - prev)
        mad = float(np.mean(diff))
        changed_ratio = float(np.mean(diff > 12.0))
        return {
            "mad": round(mad, 2),
            "changed_ratio": round(changed_ratio, 4),
            "visual_changed": mad >= 2.5 or changed_ratio >= 0.02,
            "motion_active": mad >= 6.0,
        }
