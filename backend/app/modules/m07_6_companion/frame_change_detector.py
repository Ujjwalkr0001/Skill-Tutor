"""Ultra-fast local ribbon ROI change detector skipping unchanged frames."""

from __future__ import annotations

import io
import time

import numpy as np
from PIL import Image


class RibbonFrameChangeDetector:
    """Computes downscaled grayscale mean-absolute-diff over the upper ribbon ROI."""

    def __init__(
        self,
        diff_threshold: float = 2.8,
        force_refresh_seconds: float = 12.0,
        sample_width: int = 160,
        sample_height: int = 48,
    ) -> None:
        """
        Input:
            diff_threshold (float):
                Minimum mean pixel difference (0–255) indicating a meaningful UI change.
            force_refresh_seconds (float):
                Bounded periodic fallback interval ensuring subtle changes are checked.
            sample_width (int):
                Downscaled width for sub-15ms comparison.
            sample_height (int):
                Downscaled height covering the PowerPoint ribbon bar.

        Processing:
            1. Store comparison parameters and initialize per-session frame cache.

        Output:
            None: Initializes RibbonFrameChangeDetector.

        Edge Cases Considered:
            - Avoids processing cursor jitters and minor slide animations.
        """
        self._diff_threshold = diff_threshold
        self._force_refresh_seconds = force_refresh_seconds
        self._sample_size = (sample_width, sample_height)
        self._last_samples: dict[str, tuple[np.ndarray, float]] = {}

    def evaluate(
        self,
        session_id: str,
        image_bytes: bytes,
        force: bool = False,
    ) -> tuple[bool, float, float]:
        """
        Input:
            session_id (str):
                Active tutoring session identifier.
            image_bytes (bytes):
                Raw captured JPEG/PNG screenshot bytes.
            force (bool):
                When True (e.g., manual Check My Step), always triggers processing.

        Processing:
            1. Crop upper 34% ribbon ROI, convert to grayscale, resize to `160x48`.
            2. Measure mean absolute pixel difference from previous session sample.
            3. Trigger OCR if first frame, `force=True`, `mad >= diff_threshold`,
               or periodic fallback interval elapsed.

        Output:
            tuple[bool, float, float]:
                `(should_process, mad_score, detect_latency_ms)`.

        Edge Cases Considered:
            - Completes in ~5–20ms on CPU, avoiding unnecessary 2–3s OCR runs.
        """
        t0 = time.perf_counter()
        img = Image.open(io.BytesIO(image_bytes)).convert("L")
        crop_h = max(40, int(img.height * 0.34))
        roi = img.crop((0, 0, img.width, crop_h)).resize(
            self._sample_size, Image.Resampling.BILINEAR
        )
        curr = np.asarray(roi, dtype=np.float32)
        now = time.monotonic()

        prev = self._last_samples.get(session_id)
        if prev is None:
            self._last_samples[session_id] = (curr, now)
            return True, 255.0, round((time.perf_counter() - t0) * 1000, 2)

        prev_arr, prev_ts = prev
        mad = float(np.mean(np.abs(curr - prev_arr)))
        elapsed = now - prev_ts
        should_process = (
            force
            or mad >= self._diff_threshold
            or elapsed >= self._force_refresh_seconds
        )
        if should_process:
            self._last_samples[session_id] = (curr, now)
        return should_process, round(mad, 2), round((time.perf_counter() - t0) * 1000, 2)

    def clear(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session ID whose cached frame sample should be removed.

        Processing:
            1. Delete session entry if present.

        Output:
            None.

        Edge Cases Considered:
            - Safe no-op for unknown session IDs.
        """
        self._last_samples.pop(session_id, None)
