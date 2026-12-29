"""Phrase and sentence boundary segmenter for smooth streaming LLM -> TTS."""

from __future__ import annotations

import re

_BOUNDARY_RE = re.compile(r"(?<=[।.?!])\s+|(?<=,)\s+(?=.{20,})")


class StreamingTextSegmenter:
    """Buffers incremental LLM tokens and emits complete speakable clauses."""

    def __init__(self, min_segment_chars: int = 18) -> None:
        """
        Input:
            min_segment_chars (int):
                Minimum characters accumulated before emitting on soft comma boundaries.

        Processing:
            1. Store minimum chunk length and initialize empty text buffer.

        Output:
            None: Initializes StreamingTextSegmenter.

        Edge Cases Considered:
            - Prevents sending single awkward tokens directly to TTS.
        """
        self._min_chars = max(8, min_segment_chars)
        self._buffer = ""

    def push_token(self, token: str) -> list[str]:
        """
        Input:
            token (str):
                Incremental text token streamed from the reasoning model.

        Processing:
            1. Append token to internal buffer.
            2. Split along natural Devanagari/Latin sentence endings (`।`, `.`, `?`, `!`)
               or long comma boundaries.
            3. Emit completed segments while retaining trailing partial clause.

        Output:
            list[str]:
                Zero or more complete speakable segments ready for Sarvam TTS.

        Edge Cases Considered:
            - Handles Devanagari danda (`।`) for natural Hindi phrasing.
        """
        if not token:
            return []
        self._buffer += token
        parts = _BOUNDARY_RE.split(self._buffer)
        if len(parts) <= 1:
            return []
        emitted: list[str] = []
        for seg in parts[:-1]:
            clean = seg.strip()
            if clean:
                emitted.append(clean)
        self._buffer = parts[-1]
        return emitted

    def flush(self) -> str | None:
        """
        Input:
            None.

        Processing:
            1. Return any remaining buffered text and reset buffer to empty.

        Output:
            str | None:
                Final buffered segment, or None if buffer was empty.

        Edge Cases Considered:
            - Ensures final short clause is never dropped at end of LLM stream.
        """
        leftover = self._buffer.strip()
        self._buffer = ""
        return leftover or None


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[।.?!])\s+")
_SENTENCE_END_CHARS = (".", "!", "?", "।", '"', "'", "”", "’")


def split_sentences(text: str) -> list[str]:
    """Split text into complete sentences using Latin and Devanagari terminators."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return []
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(cleaned) if part.strip()]


def trim_to_sentence_boundary(text: str, *, truncated: bool = False) -> str:
    """
    Input:
        text (str): Tutor reply text produced by the reasoning model.
        truncated (bool): True only when upstream confirmed length truncation
            (e.g. `finish_reason == "length"`).

    Processing:
        1. Normalize whitespace.
        2. Return text unchanged when `truncated` is False or it already ends with
           a sentence terminator (never silently drop a valid unpunctuated final sentence).
        3. Otherwise drop only the incomplete trailing fragment after the last complete
           sentence terminator.

    Output:
        str: Safe speakable text aligned with sentence boundaries.

    Edge Cases Considered:
        - Preserves single short clauses even when `truncated=True`.
        - Keeps Devanagari danda (`।`) and Latin terminators (`.`, `?`, `!`).
    """
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned or not truncated or cleaned.endswith(_SENTENCE_END_CHARS):
        return cleaned
    parts = split_sentences(cleaned)
    if len(parts) <= 1:
        return cleaned
    complete = [p for p in parts[:-1] if p.endswith(_SENTENCE_END_CHARS)]
    if complete:
        return " ".join(complete)
    return cleaned
