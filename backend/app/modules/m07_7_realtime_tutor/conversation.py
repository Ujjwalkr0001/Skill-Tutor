"""Conversational turn-taking, preemptive response preparation, and barge-in control."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from backend.app.modules.m07_7_realtime_tutor.schemas import PreparedResponse


class TurnState(BaseModel):
    """Independent speech activity state for learner and tutor."""

    learner_speaking: bool = False
    tutor_speaking: bool = False
    response_generation_id: int = 0
    pending_transcript: str = ""
    awaiting_learner_action: bool = False


class TurnManager:
    """Tracks full-duplex learner/tutor speech turns and stale generation rejection."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize per-session `TurnState` map.

        Output:
            None: Initializes TurnManager.

        Edge Cases Considered:
            - Initializes clean idle turns lazily.
        """
        self._turns: dict[str, TurnState] = {}

    def get(self, session_id: str) -> TurnState:
        """
        Input:
            session_id (str):
                Session identifier.

        Processing:
            1. Return existing or new `TurnState`.

        Output:
            TurnState:
                Current speech turn state.

        Edge Cases Considered:
            - Safe for first access.
        """
        if session_id not in self._turns:
            self._turns[session_id] = TurnState()
        return self._turns[session_id]

    def on_learner_speech_start(self, session_id: str) -> int:
        """
        Input:
            session_id (str):
                Session identifier.

        Processing:
            1. Mark learner speaking=True.
            2. If tutor was speaking, stop tutor flag and bump `response_generation_id`
               immediately (barge-in interruption).

        Output:
            int:
                Updated `response_generation_id`.

        Edge Cases Considered:
            - Leaves generation valid when learner speaks during silence.
        """
        turn = self.get(session_id)
        turn.learner_speaking = True
        if turn.tutor_speaking:
            turn.tutor_speaking = False
            turn.response_generation_id += 1
        return turn.response_generation_id

    def on_learner_speech_end(self, session_id: str, final_transcript: str = "") -> None:
        """
        Input:
            session_id (str):
                Session identifier.
            final_transcript (str):
                Recognized utterance text.

        Processing:
            1. Mark learner speaking=False and store transcript.

        Output:
            None.

        Edge Cases Considered:
            - Handles empty transcripts safely.
        """
        turn = self.get(session_id)
        turn.learner_speaking = False
        turn.pending_transcript = final_transcript

    def is_audio_generation_valid(self, session_id: str, generation_id: int) -> bool:
        """
        Input:
            session_id (str):
                Session identifier.
            generation_id (int):
                Generation ID attached to an audio chunk.

        Processing:
            1. Confirm chunk's generation matches the session's active generation.

        Output:
            bool:
                True if safe to play, False if stale and must be discarded.

        Edge Cases Considered:
            - Guarantees zero stale audio playback after barge-in.
        """
        return self.get(session_id).response_generation_id == generation_id


class PreemptiveResponseManager:
    """Caches conditionally prepared next-step responses invalidated on mismatch."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize bounded prepared-response storage and waste counters.

        Output:
            None: Initializes PreemptiveResponseManager.

        Edge Cases Considered:
            - Tracks wasted speculative preparations honestly for cost visibility.
        """
        self._prepared: dict[str, PreparedResponse] = {}
        self.wasted_count = 0
        self.used_count = 0

    def store(self, response: PreparedResponse) -> None:
        """
        Input:
            response (PreparedResponse):
                Speculatively prepared next-step instruction.

        Processing:
            1. Store keyed by `session_id`, counting prior unused entry as wasted.

        Output:
            None.

        Edge Cases Considered:
            - Limits memory to one prepared response per session.
        """
        if response.session_id in self._prepared:
            self.wasted_count += 1
        self._prepared[response.session_id] = response

    def claim_if_valid(
        self,
        session_id: str,
        current_step_id: str,
        observed_attributes: dict[str, Any],
        current_state_version: int,
        now_ms: float,
    ) -> PreparedResponse | None:
        """
        Input:
            session_id (str):
                Active session ID.
            current_step_id (str):
                Active completed step ID.
            observed_attributes (dict[str, Any]):
                Latest verified observed semantic attributes.
            current_state_version (int):
                Current stabilized state version.
            now_ms (float):
                Current monotonic timestamp in ms.

        Processing:
            1. Pop stored prepared response for `session_id`.
            2. Validate expiration, step ID, state version, and all required
               completion conditions against `observed_attributes`.
            3. Count wasted if invalidated; count used if approved.

        Output:
            PreparedResponse | None:
                Approved prepared response, or None if discarded.

        Edge Cases Considered:
            - Never plays speculative audio when completion evidence is missing or expired.
        """
        prep = self._prepared.pop(session_id, None)
        if prep is None:
            return None
        conditions_met = all(
            str(observed_attributes.get(k, "")).strip().lower() == str(v).strip().lower()
            for k, v in prep.required_completion_conditions.items()
        )
        valid = (
            now_ms <= prep.expires_at
            and prep.current_step_id == current_step_id
            and prep.required_state_version == current_state_version
            and conditions_met
        )
        if not valid:
            self.wasted_count += 1
            return None
        self.used_count += 1
        return prep
