"""In-memory session manager for Module 7.5 Checkpoint 2 demo."""

from __future__ import annotations

import uuid

from backend.app.modules.m07_5_demo.schemas import DemoLesson, DemoSessionState, DemoStep


class DemoSessionManager:
    """Manages active Checkpoint 2 tutoring sessions in memory (no screen persistence)."""

    def __init__(self, lesson: DemoLesson | None = None) -> None:
        """
        Input:
            None.

        Processing:
            1. Store an explicitly supplied lesson, when used by a test or legacy demo.
            2. Initialize session dictionary.

        Output:
            None: Initializes DemoSessionManager.

        Edge Cases Considered:
            - Keeps screenshots out of persistent disk/database storage.
        """
        self._lesson = lesson
        self._sessions: dict[str, DemoSessionState] = {}

    def get_lesson(self) -> DemoLesson:
        """
        Input:
            None.

        Processing:
            1. Return the loaded PowerPoint demonstration lesson.

        Output:
            DemoLesson:
                Current demo lesson aggregate.

        Edge Cases Considered:
            - Explicitly labeled as `DEMO_FIXTURE`.
        """
        if self._lesson is None:
            raise RuntimeError("No lesson is bound to this session manager.")
        return self._lesson

    def start_session(self, language: str = "hi-IN") -> DemoSessionState:
        """
        Input:
            language (str):
                Initial teaching language code (default `hi-IN`).

        Processing:
            1. Create a fresh `DemoSessionState` with a unique session ID.

        Output:
            DemoSessionState:
                Initialized active session.

        Edge Cases Considered:
            - Always starts at step index 0 with empty completed list.
        """
        session_id = f"sess_{uuid.uuid4().hex[:10]}"
        state = DemoSessionState(session_id=session_id, language=language)
        self._sessions[session_id] = state
        return state

    def get_or_create_session(self, session_id: str, language: str = "hi-IN") -> DemoSessionState:
        """
        Input:
            session_id (str):
                Session identifier supplied by the browser.
            language (str):
                Fallback language if a new session must be created.

        Processing:
            1. Return existing session if found; otherwise initialize under `session_id`.

        Output:
            DemoSessionState:
                Active session state.

        Edge Cases Considered:
            - Prevents crashes after hot reloads while preserving session isolation.
        """
        if session_id not in self._sessions:
            self._sessions[session_id] = DemoSessionState(
                session_id=session_id, language=language
            )
        return self._sessions[session_id]

    def get_current_step(self, session: DemoSessionState) -> DemoStep:
        """
        Input:
            session (DemoSessionState):
                Active tutoring session.

        Processing:
            1. Clamp `current_step_index` inside valid lesson step bounds.

        Output:
            DemoStep:
                Active practical step with ExpectedState.

        Edge Cases Considered:
            - Returns the final step safely after all steps are completed.
        """
        lesson = self.get_lesson()
        idx = max(0, min(session.current_step_index, len(lesson.steps) - 1))
        return lesson.steps[idx]

    def advance_step(self, session: DemoSessionState) -> DemoStep:
        """
        Input:
            session (DemoSessionState):
                Active tutoring session whose current step was verified CORRECT.

        Processing:
            1. Record current `step_id` in `completed_step_ids`.
            2. Advance `current_step_index` if additional steps remain.

        Output:
            DemoStep:
                Next active practical step (or final step if complete).

        Edge Cases Considered:
            - Prevents duplicate entries in `completed_step_ids`.
        """
        current = self.get_current_step(session)
        if current.step_id not in session.completed_step_ids:
            session.completed_step_ids.append(current.step_id)
        if session.current_step_index < len(self._lesson.steps) - 1:
            session.current_step_index += 1
        return self.get_current_step(session)

    def reset_session(self, session_id: str) -> DemoSessionState:
        """
        Input:
            session_id (str):
                Session ID to reset to step 0.

        Processing:
            1. Preserve selected language while resetting progress and cached observations.

        Output:
            DemoSessionState:
                Cleanly reset session state.

        Edge Cases Considered:
            - Works even if the session did not previously exist.
        """
        prev = self._sessions.get(session_id)
        lang = prev.language if prev else "hi-IN"
        state = DemoSessionState(session_id=session_id, language=lang)
        self._sessions[session_id] = state
        return state

    def stop_session(self, session_id: str) -> DemoSessionState | None:
        """
        Input:
            session_id (str):
                Session identifier to deactivate.

        Processing:
            1. Mark `is_active=False` and clear cached audio/observation.

        Output:
            DemoSessionState | None:
                Deactivated session or None if unknown.

        Edge Cases Considered:
            - Safe no-op for nonexistent session IDs.
        """
        sess = self._sessions.get(session_id)
        if sess is not None:
            sess.is_active = False
            sess.last_audio_base64 = None
        return sess
