"""Subtitle parsing (WebVTT, SRT, JSON) and transcript segment normalization."""

from __future__ import annotations

import json
import re

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m03_resources.enums import CaptionSourceType
from backend.app.modules.m03_resources.schemas import TranscriptSegment

_TIMESTAMP_PATTERN = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
_TAG_PATTERN = re.compile(r"<[^>]+>")


def _parse_timestamp_seconds(raw_ts: str) -> float:
    """
    Input:
        raw_ts (str):
            Subtitle timestamp string in `HH:MM:SS.mmm`, `HH:MM:SS,mmm`, or `MM:SS.mmm` format.

    Processing:
        1. Match hours (optional), minutes, seconds, and milliseconds via regex.
        2. Convert components into total seconds rounded to 3 decimal places.

    Output:
        float:
            Timestamp offset in seconds.

    Edge Cases Considered:
        - Supports both dot (WebVTT) and comma (SRT) millisecond separators.
    """
    match = _TIMESTAMP_PATTERN.search(raw_ts.strip())
    if not match:
        raise ValidationError(
            message=f"Invalid subtitle timestamp: '{raw_ts}'.",
            details={"timestamp": raw_ts},
        )
    hours = int(match.group(1)) if match.group(1) else 0
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4))
    return round(hours * 3600 + minutes * 60 + seconds + millis / 1000.0, 3)


def normalize_transcript_segments(
    segments: list[TranscriptSegment],
) -> list[TranscriptSegment]:
    """
    Input:
        segments (list[TranscriptSegment]):
            Parsed caption segments to normalize.

    Processing:
        1. Strip inline HTML/VTT tags and collapse extra whitespace in segment text.
        2. Skip empty text segments.
        3. Validate non-negative `start_seconds` and `end_seconds >= start_seconds` when present.
        4. Assign sequential `segment-XXX` identifiers while preserving overlapping segments.

    Output:
        list[TranscriptSegment]:
            Normalized list of valid timestamped TranscriptSegment instances.

    Edge Cases Considered:
        - Preserves valid overlapping caption segments without dropping content.
        - Rejects invalid negative or reversed timestamp ranges with ValidationError.
    """
    normalized: list[TranscriptSegment] = []
    for seg in segments:
        clean_text = _TAG_PATTERN.sub("", seg.text)
        clean_text = " ".join(clean_text.split())
        if not clean_text:
            continue

        if seg.start_seconds < 0:
            raise ValidationError(
                message="Transcript segment start_seconds cannot be negative.",
                details={"segment_id": seg.segment_id},
            )
        if seg.end_seconds is not None and seg.end_seconds < seg.start_seconds:
            raise ValidationError(
                message="Transcript segment end_seconds cannot precede start_seconds.",
                details={"segment_id": seg.segment_id},
            )

        normalized.append(
            TranscriptSegment(
                segment_id=f"segment-{len(normalized) + 1:03d}",
                start_seconds=seg.start_seconds,
                end_seconds=seg.end_seconds,
                text=clean_text,
                language=seg.language,
                source_type=seg.source_type,
            )
        )
    return normalized


def parse_subtitle_file(
    raw_content: str,
    subtitle_format: str,
    language: str | None = None,
    source_type: CaptionSourceType = CaptionSourceType.UNKNOWN,
) -> list[TranscriptSegment]:
    """
    Input:
        raw_content (str):
            Raw caption file text (WebVTT, SRT, or structured JSON array).
        subtitle_format (str):
            Format identifier (`'vtt'`, `'webvtt'`, `'srt'`, or `'json'`).
        language (str | None):
            Optional caption language code preserved on segments.
        source_type (CaptionSourceType):
            Caption origin category (manual, auto-generated, translated, unknown).

    Processing:
        1. Normalize format identifier to lowercase.
        2. Dispatch to JSON parser or cue-block parser (WebVTT / SRT).
        3. Normalize parsed segments via `normalize_transcript_segments()`.

    Output:
        list[TranscriptSegment]:
            Normalized list of timestamped caption segments.

    Edge Cases Considered:
        - Returns empty list for empty/whitespace-only caption files.
        - Rejects unsupported subtitle formats with ValidationError.
    """
    if not raw_content or not raw_content.strip():
        return []

    fmt = subtitle_format.strip().lower()
    if fmt == "json":
        try:
            items = json.loads(raw_content)
        except json.JSONDecodeError as exc:
            raise ValidationError(
                message="Malformed JSON transcript content.",
                details={"format": fmt},
            ) from exc
        if not isinstance(items, list):
            raise ValidationError(
                message="JSON transcript content must be a list of segment objects.",
                details={"format": fmt},
            )
        raw_segments = [
            TranscriptSegment(
                segment_id=str(item.get("segment_id", f"raw-{idx}")),
                start_seconds=float(item["start_seconds"]),
                end_seconds=(
                    float(item["end_seconds"]) if item.get("end_seconds") is not None else None
                ),
                text=str(item.get("text", "")),
                language=item.get("language", language),
                source_type=source_type,
            )
            for idx, item in enumerate(items, start=1)
        ]
        return normalize_transcript_segments(raw_segments)

    if fmt not in {"vtt", "webvtt", "srt"}:
        raise ValidationError(
            message=f"Unsupported subtitle format: '{subtitle_format}'.",
            details={"format": subtitle_format},
        )

    blocks = re.split(r"\r?\n\s*\r?\n", raw_content.strip())
    parsed: list[TranscriptSegment] = []
    for idx, block in enumerate(blocks, start=1):
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines or lines[0].upper().startswith("WEBVTT"):
            continue
        arrow_idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if arrow_idx is None:
            continue
        time_line = lines[arrow_idx]
        start_raw, end_raw = time_line.split("-->", 1)
        start_sec = _parse_timestamp_seconds(start_raw)
        end_sec = _parse_timestamp_seconds(end_raw.split()[0])
        text = " ".join(lines[arrow_idx + 1 :])
        parsed.append(
            TranscriptSegment(
                segment_id=f"raw-{idx}",
                start_seconds=start_sec,
                end_seconds=end_sec,
                text=text,
                language=language,
                source_type=source_type,
            )
        )
    return normalize_transcript_segments(parsed)


def select_caption_language(
    available_languages: list[str],
    preferred_languages: list[str],
) -> str | None:
    """
    Input:
        available_languages (list[str]):
            Caption language codes reported by the source provider.
        preferred_languages (list[str]):
            Learner's ordered preferred language codes.

    Processing:
        1. Return None if `available_languages` is empty.
        2. Match exact case-insensitive language codes against `preferred_languages`.
        3. Match base language prefix (e.g., `hi` matches `hi-IN`).
        4. Fall back to the first available original-language caption track.

    Output:
        str | None:
            Selected caption language code or None if none available.

    Edge Cases Considered:
        - Preserves original-language captions without auto-translation.
    """
    if not available_languages:
        return None

    lower_map = {code.lower(): code for code in available_languages}
    for pref in preferred_languages:
        p_low = pref.lower()
        if p_low in lower_map:
            return lower_map[p_low]
        base = p_low.split("-", 1)[0]
        for avail_low, avail_orig in lower_map.items():
            if avail_low.split("-", 1)[0] == base:
                return avail_orig
    return available_languages[0]
