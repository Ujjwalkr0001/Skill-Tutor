"""Persistent LiveSession registry and SharedMultimodalContext synchronization."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any

from backend.app.modules.m07_8_live_conversation.enums import ConnectionState
from backend.app.modules.m07_8_live_conversation.schemas import (
    LiveSession,
    SharedMultimodalContext,
)


class LiveSessionManager:
    """Manages persistent multi-dimensional LiveSessions and shared multimodal context."""

    def __init__(self, max_turns: int = 12) -> None:
        """
        Input:
            max_turns (int):
                Maximum recent conversation turns retained in shared context.

        Processing:
            1. Initialize session and context dictionaries.

        Output:
            None: Initializes LiveSessionManager.

        Edge Cases Considered:
            - Bounds memory usage across long continuous calls.
        """
        self._max_turns = max(2, max_turns)
        self._sessions: dict[str, LiveSession] = {}
        self._contexts: dict[str, SharedMultimodalContext] = {}

    def start_session(
        self,
        lesson_id: str = "demo_ppt_object_animations",
        preferred_language: str = "hi-IN",
        media_source_type: str = "DESKTOP_SCREEN",
        session_id: str | None = None,
    ) -> LiveSession:
        """
        Input:
            lesson_id (str):
                Selected lesson identifier.
            preferred_language (str):
                BCP-47 teaching language code.
            media_source_type (str):
                Visual stream category (`DESKTOP_SCREEN`, `CAMERA`, etc.).
            session_id (str | None):
                Optional caller-provided identifier.

        Processing:
            1. Create a persistent `LiveSession` with `CONNECTED` state.
            2. Initialize paired `SharedMultimodalContext`.

        Output:
            LiveSession:
                Newly initialized persistent session.

        Edge Cases Considered:
            - Generates unique session ID when omitted.
        """
        sid = session_id or f"live_{uuid.uuid4().hex[:10]}"
        session = LiveSession(
            session_id=sid,
            lesson_id=lesson_id,
            preferred_language=preferred_language,
            media_source_type=media_source_type,
            connection_state=ConnectionState.CONNECTED,
        )
        self._sessions[sid] = session
        self._contexts[sid] = SharedMultimodalContext(
            session_id=sid,
            learner_id=session.learner_id,
            lesson_id=lesson_id,
            current_step_id=session.current_step_id,
        )
        return session

    def get_session(self, session_id: str) -> LiveSession | None:
        """
        Input:
            session_id (str):
                Target session identifier.

        Processing:
            1. Look up session by ID.

        Output:
            LiveSession | None:
                Matching session or None.

        Edge Cases Considered:
            - Returns None cleanly for unknown or closed sessions.
        """
        return self._sessions.get(session_id)

    def update_visual_context(
        self,
        session_id: str,
        observed_state: dict[str, Any],
        transition: dict[str, Any] | None = None,
    ) -> SharedMultimodalContext | None:
        """
        Input:
            session_id (str):
                Active session identifier.
            observed_state (dict[str, Any]):
                Latest stabilized visual state.
            transition (dict[str, Any] | None):
                Optional detected semantic transition.

        Processing:
            1. Refresh `latest_observed_state`, increment `context_version`, and record
               monotonic `visual_context_timestamp`.

        Output:
            SharedMultimodalContext | None:
                Updated shared context snapshot, or None if session absent.

        Edge Cases Considered:
            - Keeps only the most recent 10 transitions to bound RAM.
        """
        ctx = self._contexts.get(session_id)
        sess = self._sessions.get(session_id)
        if ctx is None or sess is None:
            return None
        ctx.latest_observed_state = dict(observed_state)
        ctx.visual_context_timestamp = time.monotonic()
        ctx.context_version += 1
        if transition is not None:
            ctx.recent_semantic_transitions.append(transition)
            del ctx.recent_semantic_transitions[:-10]
        sess.last_activity_at = datetime.now(UTC)
        return ctx

    def record_turn(
        self,
        session_id: str,
        role: str,
        text: str,
    ) -> SharedMultimodalContext | None:
        """
        Input:
            session_id (str):
                Active session identifier.
            role (str):
                Speaker role (`learner` or `tutor`).
            text (str):
                Spoken or transcribed utterance.

        Processing:
            1. Append turn entry and trim to `self._max_turns`.
            2. Update `audio_context_timestamp` and `latest_user_transcript` if learner.

        Output:
            SharedMultimodalContext | None:
                Updated context snapshot or None.

        Edge Cases Considered:
            - Bounds retained conversation history cleanly.
        """
        ctx = self._contexts.get(session_id)
        if ctx is None:
            return None
        ctx.recent_conversation_turns.append({"role": role, "text": text})
        del ctx.recent_conversation_turns[: -self._max_turns]
        ctx.audio_context_timestamp = time.monotonic()
        if role == "learner":
            ctx.latest_user_transcript = text
        return ctx

    def get_context(self, session_id: str) -> SharedMultimodalContext | None:
        """
        Input:
            session_id (str):
                Target session identifier.

        Processing:
            1. Return the current shared multimodal context snapshot.

        Output:
            SharedMultimodalContext | None:
                Context snapshot or None.

        Edge Cases Considered:
            - Safe read helper.
        """
        return self._contexts.get(session_id)

    def end_session(self, session_id: str) -> LiveSession | None:
        """
        Input:
            session_id (str):
                Session ID to terminate cleanly.

        Processing:
            1. Mark session inactive and `ConnectionState.ENDED`.
            2. Purge cached multimodal context.

        Output:
            LiveSession | None:
                Terminated session or None if unknown.

        Edge Cases Considered:
            - Safe idempotent cleanup if called repeatedly.
        """
        sess = self._sessions.get(session_id)
        if sess is not None:
            sess.is_active = False
            sess.connection_state = ConnectionState.ENDED
        self._contexts.pop(session_id, None)
        return sess
