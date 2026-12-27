"""Causal recorded-stream replay and intervention evaluation metrics."""

from __future__ import annotations

from collections.abc import Iterator

from backend.app.modules.m07_7_realtime_tutor.enums import InterventionType
from backend.app.modules.m07_7_realtime_tutor.schemas import (
    AnnotationSample,
    InterventionDecision,
    VisualFrame,
)


class RecordedStreamReplay:
    """Exposes timestamped frames strictly causally (zero future frame leakage)."""

    def __init__(self, frames: list[VisualFrame]) -> None:
        """
        Input:
            frames (list[VisualFrame]):
                Recorded sequence of frames (may arrive unsorted).

        Processing:
            1. Sort frames ascending by `captured_at` timestamp and store causally.

        Output:
            None: Initializes RecordedStreamReplay.

        Edge Cases Considered:
            - Handles unsorted recorded inputs cleanly while preserving causal order.
        """
        self._frames = sorted(frames, key=lambda f: f.captured_at)
        self._cursor = 0

    def iter_causal_up_to(self, current_ts: float) -> Iterator[VisualFrame]:
        """
        Input:
            current_ts (float):
                Simulated current wall-clock/monotonic timestamp.

        Processing:
            1. Yield ONLY frames whose `captured_at <= current_ts` and advance cursor.
            2. Never peek at or yield any frame with `captured_at > current_ts`.

        Output:
            Iterator[VisualFrame]:
                Strictly causal frames available up to `current_ts`.

        Edge Cases Considered:
            - Guarantees zero future information leakage during online evaluation.
        """
        while self._cursor < len(self._frames):
            frame = self._frames[self._cursor]
            if frame.captured_at > current_ts:
                break
            self._cursor += 1
            yield frame


def evaluate_interventions(
    annotations: list[AnnotationSample],
    decisions: list[InterventionDecision],
) -> dict[str, float | int]:
    """
    Input:
        annotations (list[AnnotationSample]):
            Ground-truth or explicitly synthetic annotated learning windows.
        decisions (list[InterventionDecision]):
            Decisions emitted by the intervention policy.

    Processing:
        1. Compute counts of silent windows preserved, premature/unnecessary speeches,
           and valid timely interventions matching expected or acceptable alternatives.

    Output:
        dict[str, float | int]:
            Measured precision, recall, silence preservation rate, and raw counts.

    Edge Cases Considered:
        - Returns zeroed rates safely when `annotations` is empty.
    """
    if not annotations:
        return {
            "total_annotations": 0,
            "intervention_precision": 0.0,
            "intervention_recall": 0.0,
            "appropriate_silence_rate": 0.0,
            "unnecessary_interventions": 0,
        }

    speaking = [d for d in decisions if d.should_speak]
    silent_expected = [a for a in annotations if a.should_remain_silent]
    speak_expected = [a for a in annotations if not a.should_remain_silent]

    true_pos = 0
    for ann in speak_expected:
        allowed = {ann.expected_intervention_type, *ann.acceptable_alternative_interventions}
        if any(d.intervention_type in allowed for d in speaking):
            true_pos += 1

    unnecessary = 0
    for ann in silent_expected:
        start = ann.acceptable_intervention_window_start or ann.action_start_timestamp
        end = ann.acceptable_intervention_window_end or (
            ann.action_completion_timestamp or float("inf")
        )
        violated = any(
            d.intervention_type != InterventionType.WAIT
            and start <= d.earliest_delivery_at <= end
            for d in speaking
        )
        if violated:
            unnecessary += 1

    precision = (true_pos / len(speaking)) if speaking else (1.0 if not speak_expected else 0.0)
    recall = (true_pos / len(speak_expected)) if speak_expected else 1.0
    silence_rate = (
        (len(silent_expected) - unnecessary) / len(silent_expected)
        if silent_expected
        else 1.0
    )
    return {
        "total_annotations": len(annotations),
        "speaking_decisions": len(speaking),
        "true_positive_interventions": true_pos,
        "unnecessary_interventions": unnecessary,
        "intervention_precision": round(precision, 3),
        "intervention_recall": round(recall, 3),
        "appropriate_silence_rate": round(silence_rate, 3),
    }
