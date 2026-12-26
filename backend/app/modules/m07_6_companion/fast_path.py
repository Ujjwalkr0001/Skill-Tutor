"""Fast vs slow reasoning path router and in-memory Bulbul audio phrase cache."""

from __future__ import annotations

from backend.app.modules.m07_5_demo.schemas import (
    DemoStep,
    ObservedState,
    TutorFeedback,
    VerificationResult,
)

_FAST_PATH_TABS = {"Home", "Insert", "Transitions", "Slide Show"}


def try_fast_path_feedback(
    step: DemoStep,
    observed: ObservedState,
    verification: VerificationResult,
    language: str = "hi-IN",
) -> TutorFeedback | None:
    """
    Input:
        step (DemoStep):
            Current practical step.
        observed (ObservedState):
            Dynamic OCR-derived screen state (never hardcoded).
        verification (VerificationResult):
            Deterministic ExpectedState vs ObservedState verdict.
        language (str):
            Learner teaching language (`hi-IN` or `en-IN`).

    Processing:
        1. Return `None` so live Sarvam LLM (`sarvam-105b-conversations`) generates
           natural, contextual, non-repetitive tutoring grounded in the full screen
           and actual next lesson step.

    Output:
        TutorFeedback | None:
            Always `None` to prioritize real contextual LLM reasoning over canned phrases.

    Edge Cases Considered:
        - Eliminates repetitive canned strings like 'bilkul sahi ab agla step kijiye'.
    """
    _ = (step, observed, verification, language)
    return None


class TtsAudioCache:
    """Bounded in-memory cache of real Sarvam Bulbul WAV bytes keyed by phrase."""

    def __init__(self, max_items: int = 40) -> None:
        """
        Input:
            max_items (int):
                Maximum cached spoken feedback phrases.

        Processing:
            1. Initialize dictionary cache.

        Output:
            None: Initializes TtsAudioCache.

        Edge Cases Considered:
            - Only caches real audio previously returned by Sarvam Bulbul v3.
        """
        self._max_items = max(5, max_items)
        self._cache: dict[tuple[str, str, str], str] = {}

    def get(self, language: str, speaker: str, text: str) -> str | None:
        """
        Input:
            language (str):
                BCP-47 language code.
            speaker (str):
                Bulbul speaker name.
            text (str):
                Spoken feedback text.

        Processing:
            1. Return cached base64 WAV string if present.

        Output:
            str | None:
                Cached base64 WAV or None on cache miss.

        Edge Cases Considered:
            - Strips surrounding whitespace before lookup.
        """
        return self._cache.get((language.strip().lower(), speaker.strip().lower(), text.strip()))

    def put(self, language: str, speaker: str, text: str, audio_base64: str) -> None:
        """
        Input:
            language (str):
                BCP-47 language code.
            speaker (str):
                Bulbul speaker name.
            text (str):
                Spoken feedback text.
            audio_base64 (str):
                Real WAV audio bytes returned by Sarvam Bulbul v3.

        Processing:
            1. Evict oldest key if cache exceeds `self._max_items`.
            2. Store base64 audio string.

        Output:
            None.

        Edge Cases Considered:
            - Skips empty audio payloads.
        """
        if not audio_base64:
            return
        if len(self._cache) >= self._max_items:
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        key = (language.strip().lower(), speaker.strip().lower(), text.strip())
        self._cache[key] = audio_base64
