"""Hindi, Hinglish, and English semantic turn detector & backchannel classifier."""

from __future__ import annotations

import re

from backend.app.modules.m07_8_live_conversation.enums import UtteranceKind
from backend.app.modules.m07_8_live_conversation.schemas import TurnDecision

_BACKCHANNELS = {
    "haan",
    "han",
    "ha",
    "ji",
    "achha",
    "accha",
    "theek hai",
    "thik hai",
    "ok",
    "okay",
    "hmm",
    "hm",
    "samajh gaya",
    "samajh gayi",
    "got it",
    "right",
    "yes",
    "हां",
    "जी",
    "अच्छा",
    "ठीक है",
}

_STOP_PHRASES = (
    "ek minute",
    "ek min",
    "rukiye",
    "ruko",
    "wait",
    "stop",
    "hold on",
    "एक मिनट",
    "रुकिए",
    "रुको",
)

_PAUSE_REQUESTS = ("pause", "break", "thodi der", "baad mein")
_REPEAT_REQUESTS = ("repeat", "dobara", "phir se", "fir se", "ek baar aur", "फिर से", "दोबारा")
_COMPLETION_CONFIRMS = ("ho gaya", "kar diya", "done", "complete", "ban gaya", "हो गया", "कर दिया")

_TRAILING_CONNECTORS = {
    "aur",
    "lekin",
    "par",
    "kyunki",
    "toh",
    "ki",
    "ya",
    "hai",
    "and",
    "but",
    "or",
    "because",
    "so",
    "that",
    "the",
    "to",
    "if",
    "और",
    "लेकिन",
    "कि",
}


def classify_turn(
    transcript: str,
    silence_ms: float = 0.0,
    min_final_silence_ms: float = 950.0,
    pause_grace_ms: float = 1800.0,
) -> TurnDecision:
    """
    Input:
        transcript (str):
            Latest partial or final recognized utterance (Hindi, Hinglish, or English).
        silence_ms (float):
            Elapsed trailing silence measured since last detected speech frame.
        min_final_silence_ms (float):
            Base silence threshold for complete-looking utterances.
        pause_grace_ms (float):
            Extended grace silence threshold for mid-sentence pauses.

    Processing:
        1. Normalize whitespace and strip punctuation edges while retaining ellipsis cues.
        2. Detect empty/ultra-short noise -> `BACKGROUND_NOISE`.
        3. Detect explicit stop/interruption phrases -> `INTERRUPTION`.
        4. Detect pause/repeat/completion intent phrases.
        5. Detect short conversational backchannels (`haan`, `achha`, `theek hai`) so
           they do NOT cancel active tutor speech.
        6. Detect incomplete mid-sentence trailing connectors or ellipsis -> wait
           until `silence_ms >= pause_grace_ms`.
        7. Otherwise treat utterance as a complete `QUESTION`.

    Output:
        TurnDecision:
            Classification, response trigger flag, interruption flag, and wait hint.

    Edge Cases Considered:
        - Handles Devanagari, Romanized Hinglish, and English phrases.
        - Avoids interrupting thinking pauses like 'Sir, ye animation...'
    """
    raw = transcript.strip()
    cleaned = re.sub(r"[।?!.,]+$", "", raw.lower()).strip()
    if not cleaned or len(cleaned) < 2:
        return TurnDecision(
            kind=UtteranceKind.BACKGROUND_NOISE,
            should_trigger_response=False,
            should_interrupt_tutor=False,
            reason="Empty or ultra-short noise utterance.",
        )

    if any(p in cleaned for p in _STOP_PHRASES):
        return TurnDecision(
            kind=UtteranceKind.INTERRUPTION,
            should_trigger_response=False,
            should_interrupt_tutor=True,
            reason="Explicit stop/interruption cue detected.",
        )

    if any(p in cleaned for p in _PAUSE_REQUESTS) and len(cleaned.split()) <= 5:
        return TurnDecision(
            kind=UtteranceKind.PAUSE_REQUEST,
            should_trigger_response=True,
            should_interrupt_tutor=True,
            reason="Learner requested pause.",
        )

    if any(p in cleaned for p in _REPEAT_REQUESTS):
        return TurnDecision(
            kind=UtteranceKind.REPEAT_REQUEST,
            should_trigger_response=True,
            should_interrupt_tutor=True,
            reason="Learner requested repetition.",
        )

    if cleaned in _BACKCHANNELS:
        return TurnDecision(
            kind=UtteranceKind.ACKNOWLEDGMENT,
            should_trigger_response=False,
            should_interrupt_tutor=False,
            reason="Short backchannel acknowledgment; preserve active tutor turn.",
        )

    if any(p in cleaned for p in _COMPLETION_CONFIRMS) and len(cleaned.split()) <= 4:
        return TurnDecision(
            kind=UtteranceKind.COMPLETION_CONFIRM,
            should_trigger_response=False,
            should_interrupt_tutor=False,
            reason="Completion claim noted; awaiting visual verification evidence.",
        )

    tokens = cleaned.split()
    ends_ellipsis = raw.endswith("...") or raw.endswith("…")
    ends_connector = tokens[-1] in _TRAILING_CONNECTORS
    if (ends_ellipsis or ends_connector) and silence_ms < pause_grace_ms:
        return TurnDecision(
            kind=UtteranceKind.INCOMPLETE_PAUSE,
            should_trigger_response=False,
            should_interrupt_tutor=False,
            suggested_wait_ms=int(pause_grace_ms - silence_ms),
            reason="Mid-sentence pause detected; waiting for learner to finish.",
        )

    if silence_ms < min_final_silence_ms and not raw.endswith("?"):
        return TurnDecision(
            kind=UtteranceKind.INCOMPLETE_PAUSE,
            should_trigger_response=False,
            should_interrupt_tutor=False,
            suggested_wait_ms=int(min_final_silence_ms - silence_ms),
            reason="Trailing silence below endpointing threshold.",
        )

    return TurnDecision(
        kind=UtteranceKind.QUESTION,
        should_trigger_response=True,
        should_interrupt_tutor=True,
        reason="Completed learner utterance ready for reasoning.",
    )
