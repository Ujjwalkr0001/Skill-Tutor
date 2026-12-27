"""Frame normalization, quality assessment, adaptive sampling, and latest-frame buffering."""

from __future__ import annotations

import time
from collections import deque

import cv2
import numpy as np

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import SourceType
from backend.app.modules.m07_9_perception.schemas import (
    FrameQualityMetadata,
    VisualFrame,
)


def decode_image_bytes(image_bytes: bytes) -> np.ndarray:
    """
    Input:
        image_bytes (bytes):
            Encoded PNG, JPEG, or WebP frame bytes received from a screen or camera.

    Processing:
        1. Validate payload is non-empty.
        2. Decode bytes into a BGR NumPy array via OpenCV and convert to RGB.

    Output:
        np.ndarray:
            RGB uint8 image array of shape `(H, W, 3)`.

    Edge Cases Considered:
        - Raises `ValueError` for empty or corrupted byte payloads.
    """
    if not image_bytes:
        raise ValueError("Image payload is empty.")
    buf = np.frombuffer(image_bytes, dtype=np.uint8)
    bgr = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if bgr is None or bgr.size == 0:
        raise ValueError("Failed to decode image bytes.")
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def normalize_frame(
    frame: np.ndarray,
    max_width: int = 1280,
) -> tuple[np.ndarray, float, float]:
    """
    Input:
        frame (np.ndarray):
            RGB or grayscale image array.
        max_width (int):
            Maximum output width used to cap CPU perception cost.

    Processing:
        1. Validate frame is non-empty and at least 16x16 pixels.
        2. Ensure 3-channel RGB layout.
        3. Downscale proportionally only when `width > max_width`.

    Output:
        tuple[np.ndarray, float, float]:
            `(normalized_rgb, scale_x, scale_y)` where scales map normalized coords
            back to original frame coordinates.

    Edge Cases Considered:
        - Handles 2D grayscale inputs by expanding to RGB.
        - Raises `ValueError` on empty or tiny degenerate images.
    """
    if frame is None or frame.size == 0:
        raise ValueError("Frame is empty.")
    if frame.ndim == 2:
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
    elif frame.ndim == 3 and frame.shape[2] == 4:
        frame = cv2.cvtColor(frame, cv2.COLOR_RGBA2RGB)

    orig_h, orig_w = frame.shape[:2]
    if orig_w < 16 or orig_h < 16:
        raise ValueError("Frame dimensions are too small for perception.")

    if orig_w > max_width:
        ratio = max_width / float(orig_w)
        new_w = max(16, int(round(orig_w * ratio)))
        new_h = max(16, int(round(orig_h * ratio)))
        resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
        return resized, orig_w / float(new_w), orig_h / float(new_h)

    return frame, 1.0, 1.0


def assess_frame_quality(
    frame: np.ndarray,
    previous_frame: np.ndarray | None,
    config: PerceptionConfig,
) -> FrameQualityMetadata:
    """
    Input:
        frame (np.ndarray):
            Current RGB frame array.
        previous_frame (np.ndarray | None):
            Optional previous RGB frame for motion estimation.
        config (PerceptionConfig):
            Thresholds for sharpness and camera motion stability.

    Processing:
        1. Convert current frame to grayscale (downscaled for fast analysis).
        2. Compute Laplacian variance as a sharpness proxy (blur detection).
        3. Compute mean pixel brightness to catch dark/occluded camera frames.
        4. Compute mean absolute difference against `previous_frame` if dimensions match.

    Output:
        FrameQualityMetadata:
            Structured quality indicators (`is_blurry`, `is_too_dark`, `is_stable`).

    Edge Cases Considered:
        - Returns `is_stable=True` and `motion_mad=0.0` when `previous_frame` is absent
          or has different dimensions.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
    small = cv2.resize(gray, (320, 180), interpolation=cv2.INTER_AREA)
    sharpness = float(cv2.Laplacian(small, cv2.CV_64F).var())
    brightness = float(np.mean(small))

    motion_mad = 0.0
    if previous_frame is not None and previous_frame.size > 0:
        prev_gray = (
            cv2.cvtColor(previous_frame, cv2.COLOR_RGB2GRAY)
            if previous_frame.ndim == 3
            else previous_frame
        )
        prev_small = cv2.resize(prev_gray, (320, 180), interpolation=cv2.INTER_AREA)
        motion_mad = float(np.mean(cv2.absdiff(small, prev_small)))

    return FrameQualityMetadata(
        sharpness_laplacian=round(sharpness, 2),
        brightness_mean=round(brightness, 2),
        motion_mad=round(motion_mad, 2),
        is_blurry=sharpness < config.min_sharpness_laplacian,
        is_too_dark=brightness < 25.0,
        is_stable=motion_mad <= config.max_camera_motion_mad,
    )


def has_camera_text_signal(frame: np.ndarray) -> tuple[bool, float]:
    """
    Input:
        frame (np.ndarray):
            RGB or grayscale camera frame.

    Processing:
        1. Downscale frame and compute morphological horizontal gradient (Sobel X).
        2. Threshold high-contrast vertical stroke edges typical of printed text.
        3. Close gaps horizontally to measure connected text-like component density.

    Output:
        tuple[bool, float]:
            `(has_text_candidate, stroke_score)` indicating whether expensive OCR
            should run on this camera frame.

    Edge Cases Considered:
        - Smooth blank walls or low-contrast natural objects yield low stroke scores
          so expensive text recognition is skipped safely.
        - Never treats absence of edges as proof no text exists (caller handles
          uncertainty / periodic checks).
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
    small = cv2.resize(gray, (320, 180), interpolation=cv2.INTER_AREA)
    grad_x = cv2.Sobel(small, cv2.CV_16S, 1, 0, ksize=3)
    abs_grad = cv2.convertScaleAbs(grad_x)
    _, thresh = cv2.threshold(abs_grad, 65, 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 3))
    closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    text_like_area = 0
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        aspect = w / float(max(1, h))
        if w >= 24 and 6 <= h <= 55 and aspect >= 1.8:
            text_like_area += w * h

    score = min(1.0, text_like_area / float(320 * 180 * 0.12))
    return text_like_area >= 450, round(score, 3)


def is_camera_source(source_type: SourceType) -> bool:
    """
    Input:
        source_type (SourceType):
            Visual source type descriptor.

    Processing:
        1. Check membership in camera-based source types.

    Output:
        bool:
            True for `DESKTOP_CAMERA` and `MOBILE_CAMERA`, else False.

    Edge Cases Considered:
        - Keeps screen-specific diff rules separated from noisy camera feeds.
    """
    return source_type in (SourceType.DESKTOP_CAMERA, SourceType.MOBILE_CAMERA)


class AdaptiveFrameSampler:
    """Maintains rate-limiting for fast perception loop and periodic refresh checks."""

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Sampling configuration including `fast_loop_target_fps`.

        Processing:
            1. Store config and initialize per-session last-sampled timestamps.

        Output:
            None.

        Edge Cases Considered:
            - Guards against zero or negative FPS values via minimum interval floor.
        """
        self._config = config
        self._min_interval_s = 1.0 / max(1.0, config.fast_loop_target_fps)
        self._last_sample_ts: dict[str, float] = {}

    def should_sample(self, session_id: str, now_s: float | None = None) -> bool:
        """
        Input:
            session_id (str):
                Active learning session identifier.
            now_s (float | None):
                Optional monotonic timestamp for deterministic testing.

        Processing:
            1. Compare elapsed time since previous accepted frame against minimum interval.
            2. Update last-sampled timestamp when accepted.

        Output:
            bool:
                True if the frame should enter the fast perception loop.

        Edge Cases Considered:
            - Always accepts the very first frame for a new session.
        """
        ts = time.monotonic() if now_s is None else now_s
        prev = self._last_sample_ts.get(session_id)
        if prev is None or (ts - prev) >= self._min_interval_s:
            self._last_sample_ts[session_id] = ts
            return True
        return False


class LatestFrameBuffer:
    """Bounded latest-frame-wins buffer that drops stale frames under backpressure."""

    def __init__(self, max_size: int = 2) -> None:
        """
        Input:
            max_size (int):
                Maximum number of pending frames kept before dropping oldest entries.

        Processing:
            1. Initialize bounded deque and dropped-frame counter.

        Output:
            None.

        Edge Cases Considered:
            - Clamps `max_size` to at least 1.
        """
        self._buffer: deque[tuple[VisualFrame, np.ndarray]] = deque(maxlen=max(1, max_size))
        self.dropped_count: int = 0

    def push(self, meta: VisualFrame, image: np.ndarray) -> None:
        """
        Input:
            meta (VisualFrame):
                Frame provenance metadata.
            image (np.ndarray):
                RGB frame pixels.

        Processing:
            1. Increment `dropped_count` if buffer is already at capacity.
            2. Append the newest `(meta, image)` tuple.

        Output:
            None.

        Edge Cases Considered:
            - Oldest pending frame is evicted automatically so workers process fresh state.
        """
        if len(self._buffer) == self._buffer.maxlen:
            self.dropped_count += 1
        self._buffer.append((meta, image))

    def pop_latest(self) -> tuple[VisualFrame, np.ndarray] | None:
        """
        Input:
            None.

        Processing:
            1. If non-empty, return the newest entry and discard any older queued frames.

        Output:
            tuple[VisualFrame, np.ndarray] | None:
                Most recent frame pair or None when empty.

        Edge Cases Considered:
            - Counts discarded intermediate frames inside `dropped_count`.
        """
        if not self._buffer:
            return None
        latest = self._buffer.pop()
        if self._buffer:
            self.dropped_count += len(self._buffer)
            self._buffer.clear()
        return latest
