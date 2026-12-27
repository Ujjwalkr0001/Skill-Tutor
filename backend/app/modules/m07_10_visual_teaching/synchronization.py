"""Instruction-level voice and annotation synchronization with stale-response rejection."""

from __future__ import annotations

import threading

from backend.app.modules.m07_10_visual_teaching.enums import ProgressionDecision
from backend.app.modules.m07_10_visual_teaching.schemas import (
    AnnotationSpecification,
    MultimodalTeachingResponse,
)


class MultimodalResponseBuilder:
    """Pairs native-language voice text with synchronized annotation activation/removal events."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize monotonic per-session response generation counter.

        Output:
            None.

        Edge Cases Considered:
            - Stale TTS audio from an earlier generation ID can be discarded by clients.
        """
        self._lock = threading.Lock()
        self._gen: dict[str, int] = {}

    def build_response(
        self,
        session_id: str,
        step_id: str,
        decision: ProgressionDecision,
        spoken_text: str,
        language: str = "hi-IN",
        annotations_to_show: list[AnnotationSpecification] | None = None,
        annotations_to_remove: list[str] | None = None,
        evidence_references: list[str] | None = None,
    ) -> MultimodalTeachingResponse:
        """
        Input:
            session_id (str):
                Active learner session ID.
            step_id (str):
                Current practical step ID.
            decision (ProgressionDecision):
                Progression outcome guiding this response.
            spoken_text (str):
                Concise native-language voice prompt synchronized to these annotations.
            language (str):
                Preferred language code (`hi-IN`, `en-IN`, etc.).
            annotations_to_show (list[AnnotationSpecification] | None):
                Annotations activated alongside or just before speech playback.
            annotations_to_remove (list[str] | None):
                IDs of completed/invalidated annotations removed before next instruction.
            evidence_references (list[str] | None):
                Supporting grounding/frame provenance references.

        Processing:
            1. Increment session's `response_generation_id` atomically.
            2. Bind activation and removal event IDs into one typed response object.

        Output:
            MultimodalTeachingResponse:
                Synchronized response safe for real-time interruptible playback.

        Edge Cases Considered:
            - Allows silent visual guidance (`spoken_text=""`) without blocking rendering.
        """
        with self._lock:
            gen = self._gen.get(session_id, 0) + 1
            self._gen[session_id] = gen
        anns = list(annotations_to_show or [])
        return MultimodalTeachingResponse(
            response_generation_id=gen,
            session_id=session_id,
            step_id=step_id,
            response_type=decision,
            spoken_text=spoken_text,
            language=language,
            annotation_specifications=anns,
            annotation_activation_events=[a.annotation_id for a in anns],
            annotation_removal_events=list(annotations_to_remove or []),
            evidence_references=list(evidence_references or []),
        )

    def current_generation(self, session_id: str) -> int:
        """
        Input:
            session_id (str):
                Active learner session ID.

        Processing:
            1. Return latest issued response generation number.

        Output:
            int:
                Current monotonic generation counter.

        Edge Cases Considered:
            - Returns 0 for sessions with no issued responses yet.
        """
        with self._lock:
            return self._gen.get(session_id, 0)
