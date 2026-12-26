"""Explicit interaction state machine and generation-ID barge-in coordinator."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel


class CompanionState(StrEnum):
    """Explicit real-time interaction states synchronized with the desktop overlay."""

    IDLE = "IDLE"
    LISTENING = "LISTENING"
    PROCESSING = "PROCESSING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"
    PAUSED = "PAUSED"
    RECOVERING = "RECOVERING"
    ENDED = "ENDED"


class SessionRuntimeState(BaseModel):
    """Snapshot of a session's state machine and active response generation ID."""

    session_id: str
    state: CompanionState = CompanionState.IDLE
    generation_id: int = 0
    is_muted: bool = False
    observation_paused: bool = False


class InteractionStateMachine:
    """Tracks state transitions and invalidates stale generations on barge-in."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize empty per-session state map.

        Output:
            None: Initializes InteractionStateMachine.

        Edge Cases Considered:
            - Creates IDLE state lazily for unknown session IDs.
        """
        self._sessions: dict[str, SessionRuntimeState] = {}

    def get(self, session_id: str) -> SessionRuntimeState:
        """
        Input:
            session_id (str):
                Target companion session identifier.

        Processing:
            1. Fetch existing runtime state or initialize `IDLE` at generation 0.

        Output:
            SessionRuntimeState:
                Current session runtime state.

        Edge Cases Considered:
            - Safe for first-time session access.
        """
        if session_id not in self._sessions:
            self._sessions[session_id] = SessionRuntimeState(session_id=session_id)
        return self._sessions[session_id]

    def transition(self, session_id: str, new_state: CompanionState) -> SessionRuntimeState:
        """
        Input:
            session_id (str):
                Target session identifier.
            new_state (CompanionState):
                Explicit state to enter.

        Processing:
            1. Update session state and return snapshot.

        Output:
            SessionRuntimeState:
                Updated runtime state.

        Edge Cases Considered:
            - Never leaves ended sessions stuck in SPEAKING/LISTENING.
        """
        rt = self.get(session_id)
        rt.state = new_state
        return rt

    def begin_generation(self, session_id: str) -> int:
        """
        Input:
            session_id (str):
                Target session identifier.

        Processing:
            1. Increment monotonic `generation_id` so older in-flight frames/audio
               are automatically identified as stale and discarded.

        Output:
            int:
                Newly assigned generation identifier.

        Edge Cases Considered:
            - Monotonic integer prevents UUID collision or clock skew issues.
        """
        rt = self.get(session_id)
        rt.generation_id += 1
        return rt.generation_id

    def is_current_generation(self, session_id: str, generation_id: int) -> bool:
        """
        Input:
            session_id (str):
                Target session identifier.
            generation_id (int):
                Generation ID captured when work started.

        Processing:
            1. Compare `generation_id` against the session's latest generation ID.

        Output:
            bool:
                True if the work is still current, False if superseded/interrupted.

        Edge Cases Considered:
            - Ensures stale OCR or TTS responses are never emitted after interruption.
        """
        return self.get(session_id).generation_id == generation_id

    def interrupt(self, session_id: str) -> SessionRuntimeState:
        """
        Input:
            session_id (str):
                Target session identifier.

        Processing:
            1. Increment `generation_id` immediately to invalidate in-flight responses.
            2. Transition state to `INTERRUPTED`.

        Output:
            SessionRuntimeState:
                Interrupted runtime snapshot with bumped generation ID.

        Edge Cases Considered:
            - Local invalidation completes in sub-millisecond time (< 200ms target).
        """
        rt = self.get(session_id)
        rt.generation_id += 1
        rt.state = CompanionState.INTERRUPTED
        return rt
