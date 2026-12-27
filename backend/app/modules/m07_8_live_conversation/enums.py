"""Independent multi-dimensional state enums for Module 7.8 live conversation."""

from __future__ import annotations

from enum import IntEnum, StrEnum


class ConnectionState(StrEnum):
    """Network/transport connection lifecycle."""

    CONNECTING = "CONNECTING"
    CONNECTED = "CONNECTED"
    RECONNECTING = "RECONNECTING"
    DISCONNECTED = "DISCONNECTED"
    ENDED = "ENDED"


class LearnerAudioState(StrEnum):
    """Learner microphone and turn activity."""

    MUTED = "MUTED"
    SILENT = "SILENT"
    SPEAKING = "SPEAKING"
    TURN_PENDING = "TURN_PENDING"


class TutorAudioState(StrEnum):
    """Tutor synthesis and playback state."""

    IDLE = "IDLE"
    PREPARING = "PREPARING"
    GENERATING = "GENERATING"
    BUFFERING = "BUFFERING"
    SPEAKING = "SPEAKING"
    INTERRUPTED = "INTERRUPTED"


class VisualObservationState(StrEnum):
    """Independent visual stream processing state."""

    INACTIVE = "INACTIVE"
    OBSERVING = "OBSERVING"
    ANALYZING = "ANALYZING"
    STALE = "STALE"
    PAUSED = "PAUSED"


class LearningState(StrEnum):
    """Pedagogical task progression state."""

    WAITING_FOR_ACTION = "WAITING_FOR_ACTION"
    ACTION_IN_PROGRESS = "ACTION_IN_PROGRESS"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    DEVIATION_DETECTED = "DEVIATION_DETECTED"
    REMEDIATION = "REMEDIATION"


class UtteranceKind(StrEnum):
    """Linguistic classification of a learner utterance for turn-taking and barge-in."""

    QUESTION = "QUESTION"
    ACKNOWLEDGMENT = "ACKNOWLEDGMENT"
    INTERRUPTION = "INTERRUPTION"
    PAUSE_REQUEST = "PAUSE_REQUEST"
    REPEAT_REQUEST = "REPEAT_REQUEST"
    COMPLETION_CONFIRM = "COMPLETION_CONFIRM"
    INCOMPLETE_PAUSE = "INCOMPLETE_PAUSE"
    BACKGROUND_NOISE = "BACKGROUND_NOISE"


class SpeechSourceType(StrEnum):
    """Source trigger entering the unified SpeechArbiter."""

    LEARNER_INTERRUPTION = "LEARNER_INTERRUPTION"
    URGENT_WARNING = "URGENT_WARNING"
    LEARNER_QUESTION = "LEARNER_QUESTION"
    VISUAL_CORRECTION = "VISUAL_CORRECTION"
    STEP_COMPLETED = "STEP_COMPLETED"
    ROUTINE_GUIDANCE = "ROUTINE_GUIDANCE"
    ENCOURAGEMENT = "ENCOURAGEMENT"


class SpeechPriority(IntEnum):
    """Arbitration priority (lower integer speaks first)."""

    INTERRUPTION = 0
    URGENT_WARNING = 1
    LEARNER_QUESTION = 2
    VISUAL_CORRECTION = 3
    STEP_COMPLETED = 4
    ROUTINE_GUIDANCE = 5
    ENCOURAGEMENT = 6
