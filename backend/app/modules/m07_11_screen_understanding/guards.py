"""Latest-frame buffer, visual observation cache, and strict Gemma API budget guard."""

from __future__ import annotations

import hashlib
import threading
import time

from backend.app.modules.m07_11_screen_understanding.config import ScreenUnderstandingConfig
from backend.app.modules.m07_11_screen_understanding.enums import GemmaRejectionReason
from backend.app.modules.m07_11_screen_understanding.schemas import (
    LatestFrame,
    VisualObservationCacheEntry,
)


class LatestFrameStore:
    """Session-scoped single-frame buffer keeping only the latest authorized image bytes."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe dict holding at most one frame per session.

        Output:
            None.

        Edge Cases Considered:
            - Never encodes Base64 or uploads frames during local background capture.
        """
        self._lock = threading.Lock()
        self._frames: dict[str, LatestFrame] = {}

    def put_frame(
        self,
        session_id: str,
        image_bytes: bytes,
        source_id: str = "default_source",
        source_generation: int = 1,
        width: int = 0,
        height: int = 0,
        captured_at: float | None = None,
    ) -> LatestFrame:
        """
        Input:
            session_id (str):
                Active learner session ID.
            image_bytes (bytes):
                Raw authorized screenshot or camera bytes.
            source_id (str):
                Capture source ID.
            source_generation (int):
                Monotonic source-generation number.
            width (int):
                Optional frame width in pixels.
            height (int):
                Optional frame height in pixels.
            captured_at (float | None):
                Optional capture timestamp override.

        Processing:
            1. Compute compact SHA-256 content hash prefix for cache lookup.
            2. Replace any previous frame for `session_id` (bounded to 1 frame).

        Output:
            LatestFrame:
                Stored frame metadata snapshot.

        Edge Cases Considered:
            - Older frames are dropped immediately to prevent unbounded memory growth.
        """
        digest = hashlib.sha256(image_bytes).hexdigest()[:16] if image_bytes else ""
        frame = LatestFrame(
            session_id=session_id,
            source_id=source_id,
            source_generation=source_generation,
            captured_at=time.time() if captured_at is None else captured_at,
            image_bytes=image_bytes,
            width=width,
            height=height,
            content_hash=digest,
        )
        with self._lock:
            self._frames[session_id] = frame
        return frame

    def get_fresh(
        self,
        session_id: str,
        max_age_seconds: float,
        now_s: float | None = None,
    ) -> LatestFrame | None:
        """
        Input:
            session_id (str):
                Learner session ID.
            max_age_seconds (float):
                Maximum allowed frame age in seconds.
            now_s (float | None):
                Optional timestamp override for deterministic tests.

        Processing:
            1. Retrieve stored frame and verify elapsed age <= `max_age_seconds`.

        Output:
            LatestFrame | None:
                Fresh frame or None when missing or stale.

        Edge Cases Considered:
            - Stale frames are rejected rather than sent to Gemma.
        """
        ts = time.time() if now_s is None else now_s
        with self._lock:
            frame = self._frames.get(session_id)
        if frame is None or (ts - frame.captured_at) > max_age_seconds:
            return None
        return frame

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Session ID whose frame buffer must be cleared.

        Processing:
            1. Remove stored frame bytes immediately.

        Output:
            None.

        Edge Cases Considered:
            - Called on session end and screen-sharing permission revocation.
        """
        with self._lock:
            self._frames.pop(session_id, None)


class VisualObservationCache:
    """Caches validated Gemma observations keyed by session, source, frame hash, and step."""

    def __init__(self, enabled: bool = True) -> None:
        """
        Input:
            enabled (bool):
                Master switch controlling visual observation caching.

        Processing:
            1. Initialize thread-safe dictionary keyed by `(session_id, frame_hash, step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - Cache invalidation never triggers a new Gemma call automatically.
        """
        self._enabled = enabled
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str, str], VisualObservationCacheEntry] = {}

    def lookup(
        self,
        session_id: str,
        source_id: str,
        source_generation: int,
        frame_hash: str,
        learning_step_id: str,
    ) -> VisualObservationCacheEntry | None:
        """
        Input:
            session_id (str):
                Learner session ID.
            source_id (str):
                Active source ID.
            source_generation (int):
                Active source generation.
            frame_hash (str):
                SHA-256 content hash of the latest frame.
            learning_step_id (str):
                Current step ID (prevents reusing stale step answers).

        Processing:
            1. Return matching entry only when cache enabled and source/generation match.

        Output:
            VisualObservationCacheEntry | None:
                Reusable entry or None on miss.

        Edge Cases Considered:
            - Empty `frame_hash` always misses.
        """
        if not self._enabled or not frame_hash:
            return None
        with self._lock:
            entry = self._entries.get((session_id, frame_hash, learning_step_id))
            if entry is None:
                return None
            if entry.source_id != source_id or entry.source_generation != source_generation:
                return None
            return entry.model_copy(deep=True)

    def store(self, entry: VisualObservationCacheEntry) -> None:
        """
        Input:
            entry (VisualObservationCacheEntry):
                Validated Gemma visual observation to cache.

        Processing:
            1. Store entry under `(session_id, frame_hash, learning_step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - No-op when caching is disabled or frame hash is empty.
        """
        if not self._enabled or not entry.frame_hash:
            return
        with self._lock:
            self._entries[(entry.session_id, entry.frame_hash, entry.learning_step_id)] = entry

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Terminated session ID.

        Processing:
            1. Remove all cached visual entries belonging to `session_id`.

        Output:
            None.

        Edge Cases Considered:
            - Preserves entries belonging to other learner sessions.
        """
        with self._lock:
            keys = [k for k in self._entries if k[0] == session_id]
            for k in keys:
                self._entries.pop(k, None)


class GemmaBudgetGuard:
    """Thread-safe atomic guard enforcing utterance dedup and session/daily Gemma caps."""

    def __init__(self, config: ScreenUnderstandingConfig) -> None:
        """
        Input:
            config (ScreenUnderstandingConfig):
                Configured session and daily Gemma request caps.

        Processing:
            1. Initialize lock, per-session counters, global daily counter, and seen IDs.

        Output:
            None.

        Edge Cases Considered:
            - Prevents concurrent duplicate end-of-turn events from bypassing limits.
        """
        self._config = config
        self._lock = threading.Lock()
        self._session_counts: dict[str, int] = {}
        self._daily_count: int = 0
        self._seen_utterances: dict[str, set[str]] = {}

    def reserve(self, session_id: str, utterance_id: str) -> GemmaRejectionReason:
        """
        Input:
            session_id (str):
                Active learner session ID.
            utterance_id (str):
                Unique finalized utterance identifier.

        Processing:
            1. Reject duplicate `utterance_id` already reserved for this session.
            2. Reject when session or daily Gemma request limit is reached.
            3. Atomically reserve exactly one request slot and record `utterance_id`.

        Output:
            GemmaRejectionReason:
                `NONE` if approved and reserved; otherwise explicit rejection reason.

        Edge Cases Considered:
            - Guarantees maximum 1 Gemma call per utterance even under concurrent events.
        """
        with self._lock:
            seen = self._seen_utterances.setdefault(session_id, set())
            if utterance_id in seen:
                return GemmaRejectionReason.DUPLICATE_UTTERANCE_ID

            used_session = self._session_counts.get(session_id, 0)
            if used_session >= self._config.gemma_max_requests_per_session:
                return GemmaRejectionReason.SESSION_BUDGET_EXHAUSTED
            if self._daily_count >= self._config.gemma_max_requests_per_day:
                return GemmaRejectionReason.DAILY_BUDGET_EXHAUSTED

            seen.add(utterance_id)
            self._session_counts[session_id] = used_session + 1
            self._daily_count += 1
            return GemmaRejectionReason.NONE

    def clear_session(self, session_id: str) -> None:
        """
        Input:
            session_id (str):
                Terminated session ID.

        Processing:
            1. Remove session-scoped dedup and counter entries (daily counter persists).

        Output:
            None.

        Edge Cases Considered:
            - Preserves daily budget enforcement even if a user starts a new session.
        """
        with self._lock:
            self._session_counts.pop(session_id, None)
            self._seen_utterances.pop(session_id, None)
