"""Unified SpeechArbiter merging learner voice and visual events with cancellation."""

from __future__ import annotations

import time
from collections import deque

from backend.app.modules.m07_8_live_conversation.enums import (
    SpeechSourceType,
    TutorAudioState,
)
from backend.app.modules.m07_8_live_conversation.schemas import (
    InterruptionResult,
    LiveSession,
    ResponseEnvelope,
    SpeechRequestItem,
)


class SpeechArbiter:
    """Single arbitration queue ensuring zero overlapping or stale tutor speech."""

    def __init__(self, max_queue: int = 16) -> None:
        """
        Input:
            max_queue (int):
                Maximum queued speech items per session.

        Processing:
            1. Initialize bounded priority queues and active response tracking.

        Output:
            None: Initializes SpeechArbiter.

        Edge Cases Considered:
            - Prevents backlog of outdated visual corrections.
        """
        self._max_queue = max(2, max_queue)
        self._queues: dict[str, deque[SpeechRequestItem]] = {}
        self._active_responses: dict[str, ResponseEnvelope] = {}
        self.stale_dropped_count = 0

    def submit(self, item: SpeechRequestItem) -> None:
        """
        Input:
            item (SpeechRequestItem):
                Candidate speech request from either learner voice or visual event bridge.

        Processing:
            1. Insert item into the session queue sorted by ascending priority integer.
            2. Evict lowest-priority item if queue exceeds `max_queue`.

        Output:
            None.

        Edge Cases Considered:
            - Visual events retain their `SpeechSourceType` and are never faked as user turns.
        """
        q = self._queues.setdefault(item.session_id, deque())
        q.append(item)
        ordered = sorted(q, key=lambda r: int(r.priority))
        if len(ordered) > self._max_queue:
            ordered.pop()
            self.stale_dropped_count += 1
        q.clear()
        q.extend(ordered)

    def pop_next_valid(
        self,
        session: LiveSession,
        current_context_version: int,
        now_ms: float,
    ) -> ResponseEnvelope | None:
        """
        Input:
            session (LiveSession):
                Active persistent live session.
            current_context_version (int):
                Latest shared multimodal context version.
            now_ms (float):
                Current monotonic timestamp in milliseconds.

        Processing:
            1. Drain highest-priority item from session queue.
            2. Reject expired items, step-mismatched visual corrections, or
               context-version-stale items.
            3. Bump `session.response_generation_id`, wrap into `ResponseEnvelope`,
               and mark `tutor_audio_state=GENERATING`.

        Output:
            ResponseEnvelope | None:
                Approved generation-tagged response ready for streaming TTS, or None.

        Edge Cases Considered:
            - Direct `LEARNER_QUESTION` bypasses visual context-version staleness checks.
        """
        q = self._queues.get(session.session_id)
        if not q:
            return None

        while q:
            item = q.popleft()
            if item.expires_at_ms is not None and now_ms > item.expires_at_ms:
                self.stale_dropped_count += 1
                continue
            if item.source_type in (
                SpeechSourceType.VISUAL_CORRECTION,
                SpeechSourceType.STEP_COMPLETED,
                SpeechSourceType.ROUTINE_GUIDANCE,
            ):
                if item.step_id is not None and item.step_id != session.current_step_id:
                    self.stale_dropped_count += 1
                    continue
                if (
                    item.required_context_version is not None
                    and item.required_context_version != current_context_version
                ):
                    self.stale_dropped_count += 1
                    continue

            session.response_generation_id += 1
            env = ResponseEnvelope(
                generation_id=session.response_generation_id,
                session_id=session.session_id,
                turn_id=session.active_turn_id,
                source_type=item.source_type,
                text=item.text,
                status="ACTIVE",
            )
            session.active_response_id = env.response_id
            session.tutor_audio_state = TutorAudioState.GENERATING
            self._active_responses[session.session_id] = env
            return env
        return None

    def is_chunk_valid(self, session: LiveSession, generation_id: int) -> bool:
        """
        Input:
            session (LiveSession):
                Active live session.
            generation_id (int):
                Generation identifier attached to an audio/text chunk.

        Processing:
            1. Check exact match against `session.response_generation_id`.

        Output:
            bool:
                True if safe to emit/play, False if stale and must be dropped.

        Edge Cases Considered:
            - Guarantees zero stale audio leaks after interruption.
        """
        return session.response_generation_id == generation_id

    def interrupt_active_response(
        self,
        session: LiveSession,
        reason: str = "LEARNER_BARGE_IN",
        flush_visual_queue: bool = True,
    ) -> InterruptionResult:
        """
        Input:
            session (LiveSession):
                Active live session being interrupted.
            reason (str):
                Diagnostic reason for cancellation.
            flush_visual_queue (bool):
                Whether to discard obsolete queued visual items.

        Processing:
            1. Measure local interruption duration with monotonic clock.
            2. Cancel active `ResponseEnvelope` if present.
            3. Increment `session.response_generation_id` to invalidate late chunks.
            4. Optionally flush queued stale visual corrections.
            5. Transition `tutor_audio_state` to `INTERRUPTED`.

        Output:
            InterruptionResult:
                Cancelled response ID, new generation ID, flushed count, and latency.

        Edge Cases Considered:
            - Safe no-op on cancelled response ID when no tutor response was active.
        """
        t0 = time.perf_counter()
        active = self._active_responses.pop(session.session_id, None)
        cancelled_id = active.response_id if active else None
        if active is not None:
            active.status = "CANCELLED"

        session.response_generation_id += 1
        session.active_response_id = None
        session.tutor_audio_state = TutorAudioState.INTERRUPTED

        flushed = 0
        if flush_visual_queue and session.session_id in self._queues:
            q = self._queues[session.session_id]
            kept = deque(
                item
                for item in q
                if item.source_type == SpeechSourceType.LEARNER_QUESTION
            )
            flushed = len(q) - len(kept)
            self.stale_dropped_count += flushed
            self._queues[session.session_id] = kept

        latency_ms = round((time.perf_counter() - t0) * 1000, 3)
        return InterruptionResult(
            interrupted=(cancelled_id is not None or flushed > 0),
            cancelled_response_id=cancelled_id,
            new_generation_id=session.response_generation_id,
            flushed_queued_items=flushed,
            latency_ms=latency_ms,
            reason=reason,
        )
