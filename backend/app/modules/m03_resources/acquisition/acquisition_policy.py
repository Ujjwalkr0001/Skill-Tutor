"""Deterministic YouTube and remote video acquisition policy evaluation."""

from __future__ import annotations

from backend.app.core.config import AppSettings
from backend.app.modules.m03_resources.enums import ProcessingStrategy
from backend.app.modules.m03_resources.media.processing_strategy import (
    select_video_processing_strategy,
)
from backend.app.modules.m03_resources.schemas import AcquisitionDecision, RemoteVideoMetadata


def evaluate_acquisition_authorization(
    metadata: RemoteVideoMetadata,
    settings: AppSettings,
) -> tuple[bool, str | None]:
    """
    Input:
        metadata (RemoteVideoMetadata):
            Remote metadata describing authorization status.
        settings (AppSettings):
            Application settings controlling global acquisition enablement.

    Processing:
        1. Verify `settings.youtube_media_acquisition_enabled` is True.
        2. Verify `metadata.is_authorized_for_download` is True.
        3. Verify `metadata.availability_status` is `'available'`.

    Output:
        tuple[bool, str | None]:
            `(is_permitted, blocking_reason)`.

    Edge Cases Considered:
        - Public visibility alone never grants download authorization.
    """
    if not settings.youtube_media_acquisition_enabled:
        return False, "YouTube media acquisition is disabled by configuration."
    if not metadata.is_authorized_for_download:
        return False, "Media download authorization has not been verified for this video."
    if metadata.availability_status != "available":
        return False, f"Video is not available (status={metadata.availability_status})."
    return True, None


def validate_video_duration(
    duration_seconds: float | None,
    max_seconds: int,
) -> tuple[bool, str | None]:
    """
    Input:
        duration_seconds (float | None):
            Video duration in seconds or None if unknown.
        max_seconds (int):
            Maximum permitted duration for automatic media acquisition.

    Processing:
        1. Allow unknown duration only with a warning limitation.
        2. Reject negative durations.
        3. Reject durations strictly exceeding `max_seconds`.

    Output:
        tuple[bool, str | None]:
            `(within_limit, limitation_reason)`.

    Edge Cases Considered:
        - Treats exact boundary `duration_seconds == max_seconds` as eligible.
    """
    if duration_seconds is None:
        return False, "Video duration is unknown; automatic download skipped."
    if duration_seconds < 0:
        return False, "Video duration is invalid (negative)."
    if duration_seconds > max_seconds:
        return (
            False,
            f"Video duration ({duration_seconds}s) exceeds limit ({max_seconds}s).",
        )
    return True, None


def validate_estimated_download_size(
    estimated_bytes: int | None,
    max_size_mb: int,
) -> tuple[bool, str | None]:
    """
    Input:
        estimated_bytes (int | None):
            Estimated media file size in bytes, or None if unknown.
        max_size_mb (int):
            Configured maximum download size in megabytes.

    Processing:
        1. Compute `max_bytes = max_size_mb * 1024 * 1024`.
        2. If `estimated_bytes` is known and exceeds `max_bytes`, return False with reason.

    Output:
        tuple[bool, str | None]:
            `(within_limit, limitation_reason)`.

    Edge Cases Considered:
        - Unknown estimated size does not block if duration and byte-limit streaming apply.
    """
    max_bytes = max_size_mb * 1024 * 1024
    if estimated_bytes is not None and estimated_bytes > max_bytes:
        return (
            False,
            f"Estimated size ({estimated_bytes} bytes) exceeds limit ({max_bytes} bytes).",
        )
    return True, None


def check_available_storage(available_bytes: int, required_bytes: int) -> bool:
    """
    Input:
        available_bytes (int):
            Free disk space in bytes reported by storage.
        required_bytes (int):
            Estimated or reserve bytes needed for safe acquisition.

    Processing:
        1. Return True when `available_bytes >= max(0, required_bytes)`.

    Output:
        bool:
            True if sufficient disk space exists.

    Edge Cases Considered:
        - Guards against negative required byte values.
    """
    return available_bytes >= max(0, required_bytes)


def evaluate_video_acquisition_policy(
    metadata: RemoteVideoMetadata,
    settings: AppSettings,
    available_storage_bytes: int,
) -> AcquisitionDecision:
    """
    Input:
        metadata (RemoteVideoMetadata):
            Remote video metadata fetched from the metadata provider.
        settings (AppSettings):
            Application settings defining acquisition limits and enablement flags.
        available_storage_bytes (int):
            Free bytes currently available on local storage.

    Processing:
        1. Evaluate authorization, duration limit, estimated size limit, and disk space.
        2. Determine whether captions/transcript acquisition should be attempted.
        3. Recommend downstream Module 4 processing strategy using
           `select_video_processing_strategy()`.
        4. Collect explicit limitations whenever media is not acquired.

    Output:
        AcquisitionDecision:
            Typed decision specifying `acquire_video`, `acquire_transcript`,
            `recommended_processing_strategy`, reason, limits, and limitations.

    Edge Cases Considered:
        - Falls back to TRANSCRIPT_ONLY when video cannot be acquired but captions exist.
        - Returns UNAVAILABLE when neither media nor captions can be acquired.
        - Clearly notes missing visual procedural information on transcript-only fallback.
    """
    limitations: list[str] = []
    limits: dict[str, int | float | bool] = {
        "youtube_media_acquisition_enabled": settings.youtube_media_acquisition_enabled,
        "max_duration_seconds": settings.youtube_max_download_duration_seconds,
        "max_size_mb": settings.youtube_max_download_size_mb,
        "dense_sampling_limit_seconds": settings.video_dense_sampling_max_duration_seconds,
        "preferred_max_resolution": settings.youtube_preferred_max_resolution,
    }

    has_captions = len(metadata.available_caption_languages) > 0
    auth_ok, auth_reason = evaluate_acquisition_authorization(metadata, settings)
    dur_ok, dur_reason = validate_video_duration(
        metadata.duration_seconds, settings.youtube_max_download_duration_seconds
    )
    size_ok, size_reason = validate_estimated_download_size(
        metadata.estimated_size_bytes, settings.youtube_max_download_size_mb
    )
    reserve_bytes = metadata.estimated_size_bytes or (10 * 1024 * 1024)
    disk_ok = check_available_storage(available_storage_bytes, reserve_bytes)

    acquire_video = auth_ok and dur_ok and size_ok and disk_ok
    if not auth_ok and auth_reason:
        limitations.append(auth_reason)
    if not dur_ok and dur_reason:
        limitations.append(dur_reason)
    if not size_ok and size_reason:
        limitations.append(size_reason)
    if not disk_ok:
        limitations.append("Insufficient local disk space for media acquisition.")

    acquire_transcript = has_captions
    if not has_captions:
        limitations.append("No caption languages reported by metadata provider.")

    if not acquire_video and acquire_transcript:
        limitations.append(
            "Visual information unavailable; transcript-only does not capture visual steps."
        )

    strategy: ProcessingStrategy = select_video_processing_strategy(
        duration_seconds=metadata.duration_seconds,
        media_available=acquire_video,
        transcript_available=acquire_transcript,
        dense_sampling_limit_seconds=settings.video_dense_sampling_max_duration_seconds,
        segmented_threshold_seconds=settings.video_segmented_processing_threshold_seconds,
    )

    if acquire_video:
        reason = "Authorized video meets configured duration, size, and storage limits."
    elif acquire_transcript:
        reason = "Video media unavailable; falling back to authorized transcript only."
    else:
        reason = "Neither authorized video media nor transcript is available."

    return AcquisitionDecision(
        acquire_video=acquire_video,
        acquire_transcript=acquire_transcript,
        recommended_processing_strategy=strategy,
        decision_reason=reason,
        applicable_limits=limits,
        known_limitations=limitations,
    )
