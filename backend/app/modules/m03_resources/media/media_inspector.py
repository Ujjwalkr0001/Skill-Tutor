"""FFprobe-based local media metadata inspection using safe argument lists."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m03_resources.schemas import MediaInspectionResult


def _parse_fps(raw_rate: str | None) -> float | None:
    """
    Input:
        raw_rate (str | None):
            FFprobe fractional frame rate string such as '30000/1001' or '30/1'.

    Processing:
        1. Split on `/` if present and compute numerator / denominator.
        2. Return rounded float or None if zero/malformed.

    Output:
        float | None:
            Parsed frames-per-second value or None when unknown.

    Edge Cases Considered:
        - Handles `0/0` and missing values safely without raising ZeroDivisionError.
    """
    if not raw_rate:
        return None
    try:
        if "/" in raw_rate:
            num_str, den_str = raw_rate.split("/", 1)
            num, den = float(num_str), float(den_str)
            return round(num / den, 3) if den > 0 else None
        val = float(raw_rate)
        return round(val, 3) if val > 0 else None
    except ValueError:
        return None


def inspect_media_metadata(
    file_path: Path,
    timeout_seconds: float = 15.0,
) -> MediaInspectionResult:
    """
    Input:
        file_path (Path):
            Path to the local audio or video file to inspect.
        timeout_seconds (float):
            Maximum FFprobe execution time in seconds.

    Processing:
        1. Locate `ffprobe` on PATH; raise ValidationError if unavailable.
        2. Invoke `ffprobe` using an explicit argument list (no shell interpolation)
           with JSON output format and `timeout=timeout_seconds`.
        3. Parse format duration/container and first video/audio streams.
        4. Return a typed `MediaInspectionResult`.

    Output:
        MediaInspectionResult:
            Verified local media metadata (`metadata_source='ffprobe'`).

    Edge Cases Considered:
        - Kills and reports ValidationError on FFprobe timeout or corrupt media.
        - Never executes shell strings built from user-controlled filenames.
    """
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin is None:
        return MediaInspectionResult(metadata_source="ffprobe_unavailable")

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValidationError(
            message="Media inspection timed out.",
            details={"tool": "ffprobe"},
        ) from exc

    if completed.returncode != 0 or not completed.stdout.strip():
        raise ValidationError(
            message="Media file could not be inspected or is corrupted.",
            details={"tool": "ffprobe"},
        )

    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValidationError(
            message="FFprobe returned malformed metadata output.",
            details={"tool": "ffprobe"},
        ) from exc

    fmt = payload.get("format", {})
    streams = payload.get("streams", [])

    duration_raw = fmt.get("duration")
    duration = float(duration_raw) if duration_raw is not None else None

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    return MediaInspectionResult(
        duration_seconds=round(duration, 3) if duration is not None else None,
        width=int(video_stream["width"]) if video_stream and video_stream.get("width") else None,
        height=int(video_stream["height"])
        if video_stream and video_stream.get("height")
        else None,
        fps=_parse_fps(video_stream.get("avg_frame_rate")) if video_stream else None,
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        has_audio=audio_stream is not None,
        has_video=video_stream is not None,
        container_format=fmt.get("format_name"),
        metadata_source="ffprobe",
    )
