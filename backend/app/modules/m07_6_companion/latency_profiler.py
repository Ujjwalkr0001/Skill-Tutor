"""Monotonic-clock latency profiler computing real p50 and p95 metrics."""

from __future__ import annotations

import math
from collections import deque


def _percentile(values: list[float], pct: float) -> float | None:
    """
    Input:
        values (list[float]):
            Recorded latency samples in milliseconds.
        pct (float):
            Target percentile in [0, 100].

    Processing:
        1. Return None if no samples exist.
        2. Sort samples and select nearest-rank percentile value.

    Output:
        float | None:
            Rounded percentile latency in ms, or None if empty.

    Edge Cases Considered:
        - Single sample returns that exact sample for both p50 and p95.
    """
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 1)


class LatencyProfiler:
    """Stores bounded real latency samples per stage and reports honest p50/p95."""

    def __init__(self, max_samples: int = 200) -> None:
        """
        Input:
            max_samples (int):
                Maximum retained samples per stage name.

        Processing:
            1. Initialize bounded deque mapping.

        Output:
            None: Initializes LatencyProfiler.

        Edge Cases Considered:
            - Never fabricates metrics; unmeasured stages report empty summaries.
        """
        self._max_samples = max(10, max_samples)
        self._samples: dict[str, deque[float]] = {}

    def record(self, stage: str, latency_ms: float) -> None:
        """
        Input:
            stage (str):
                Pipeline stage name (e.g., `ocr_ms`, `tts_ms`, `fast_path_ms`).
            latency_ms (float):
                Measured monotonic elapsed duration in milliseconds.

        Processing:
            1. Ignore negative durations.
            2. Append rounded sample into bounded stage deque.

        Output:
            None.

        Edge Cases Considered:
            - Rejects negative values safely.
        """
        if latency_ms < 0:
            return
        bucket = self._samples.get(stage)
        if bucket is None:
            bucket = deque(maxlen=self._max_samples)
            self._samples[stage] = bucket
        bucket.append(round(latency_ms, 1))

    def summary(self) -> dict[str, dict[str, float | int | None]]:
        """
        Input:
            None.

        Processing:
            1. Compute sample count, p50, p95, and latest value for each recorded stage.

        Output:
            dict[str, dict[str, float | int | None]]:
                Real measured latency statistics per stage.

        Edge Cases Considered:
            - Returns `{}` when zero measurements have been recorded.
        """
        out: dict[str, dict[str, float | int | None]] = {}
        for stage, bucket in self._samples.items():
            vals = list(bucket)
            out[stage] = {
                "count": len(vals),
                "latest_ms": vals[-1] if vals else None,
                "p50_ms": _percentile(vals, 50.0),
                "p95_ms": _percentile(vals, 95.0),
            }
        return out
