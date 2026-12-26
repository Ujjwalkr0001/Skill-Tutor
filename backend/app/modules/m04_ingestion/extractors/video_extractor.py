"""FFmpeg/Pillow video audio extraction, reference frame sampling, and deduplication."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m04_ingestion.perception.image_utils import evaluate_image_quality
from backend.app.modules.m04_ingestion.schemas import ReferenceFrame


def extract_audio_track(
    video_path: Path,
    output_audio_path: Path,
    timeout_seconds: float = 60.0,
) -> Path | None:
    """
    Input:
        video_path (Path):
            Local path to source video file.
        output_audio_path (Path):
            Destination path for extracted mono 16kHz WAV audio.
        timeout_seconds (float):
            Maximum FFmpeg execution duration in seconds.

    Processing:
        1. Locate `ffmpeg` on PATH; return None if unavailable.
        2. Run FFmpeg using an argument list (no shell interpolation) to extract
           mono 16kHz WAV audio.
        3. Return `output_audio_path` on success or None if video lacks audio.

    Output:
        Path | None:
            Path to extracted WAV file, or None if unavailable/no audio stream.

    Edge Cases Considered:
        - Raises ValidationError on FFmpeg timeout.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        return None

    output_audio_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        str(output_audio_path),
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
        raise ValidationError(message="FFmpeg audio extraction timed out.") from exc

    if completed.returncode != 0 or not output_audio_path.is_file():
        return None
    return output_audio_path


def detect_duplicate_frames(frames: list[ReferenceFrame]) -> list[ReferenceFrame]:
    """
    Input:
        frames (list[ReferenceFrame]):
            Ordered list of sampled ReferenceFrame objects with optional `frame_hash`.

    Processing:
        1. Keep the first occurrence of each non-empty `frame_hash` in order.
        2. Preserve frames whose `frame_hash` is None (cannot verify duplication).

    Output:
        list[ReferenceFrame]:
            Deduplicated list of reference frames preserving temporal order.

    Edge Cases Considered:
        - Avoids sending identical static frames to expensive OCR/vision providers.
    """
    seen: set[str] = set()
    unique: list[ReferenceFrame] = []
    for frame in frames:
        if frame.frame_hash is None:
            unique.append(frame)
            continue
        if frame.frame_hash not in seen:
            seen.add(frame.frame_hash)
            unique.append(frame)
    return unique


def sample_reference_frames(
    video_path: Path,
    output_dir: Path,
    resource_version_id: uuid.UUID,
    interval_seconds: float = 5.0,
    max_frames: int = 120,
    timeout_seconds: float = 60.0,
) -> list[ReferenceFrame]:
    """
    Input:
        video_path (Path):
            Local path to source video file.
        output_dir (Path):
            Directory where sampled PNG frames will be stored.
        resource_version_id (uuid.UUID):
            Resource version ID attached to every ReferenceFrame.
        interval_seconds (float):
            Fixed sampling interval in seconds.
        max_frames (int):
            Maximum number of frames to extract.
        timeout_seconds (float):
            Maximum FFmpeg execution duration in seconds.

    Processing:
        1. Locate `ffmpeg` on PATH; return empty list if unavailable.
        2. Extract frames using `fps=1/<interval_seconds>` capped by `-vframes`.
        3. Compute SHA-256 hash and Pillow quality metadata for each frame.
        4. Deduplicate identical consecutive frames via `detect_duplicate_frames()`.

    Output:
        list[ReferenceFrame]:
            Deduplicated, quality-annotated reference frames with timestamps.

    Edge Cases Considered:
        - Never sends raw frames to an LLM directly.
        - Caps total extracted frames via `max_frames` to bound CPU/storage usage.
    """
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None or not video_path.is_file():
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    fps_expr = f"1/{max(interval_seconds, 0.25)}"
    pattern = str(output_dir / "frame_%04d.png")
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vf",
        f"fps={fps_expr}",
        "-vframes",
        str(max_frames),
        pattern,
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
        raise ValidationError(message="FFmpeg frame sampling timed out.") from exc

    if completed.returncode != 0:
        return []

    extracted_files = sorted(output_dir.glob("frame_*.png"))
    frames: list[ReferenceFrame] = []
    for idx, fpath in enumerate(extracted_files):
        raw_bytes = fpath.read_bytes()
        frame_hash = hashlib.sha256(raw_bytes).hexdigest()
        quality = evaluate_image_quality(fpath)
        timestamp_ms = int(round(idx * interval_seconds * 1000))
        frames.append(
            ReferenceFrame(
                frame_id=f"frame_{idx + 1:04d}",
                resource_version_id=resource_version_id,
                timestamp_ms=timestamp_ms,
                storage_key=fpath.name,
                original_width=quality.width or None,
                original_height=quality.height or None,
                processed_width=quality.width or None,
                processed_height=quality.height or None,
                frame_hash=frame_hash,
                sampling_reason="fixed_interval",
                quality_metadata=quality,
            )
        )
    return detect_duplicate_frames(frames)
