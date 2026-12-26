"""Deterministic downstream processing strategy selection for Module 3."""

from __future__ import annotations

from backend.app.modules.m03_resources.enums import ProcessingStrategy, ResourceType


def select_video_processing_strategy(
    duration_seconds: float | None,
    media_available: bool,
    transcript_available: bool,
    dense_sampling_limit_seconds: int = 300,
    segmented_threshold_seconds: int = 1200,
) -> ProcessingStrategy:
    """
    Input:
        duration_seconds (float | None):
            Duration of the video in seconds, or None when unknown.
        media_available (bool):
            Whether an authorized local video file is stored.
        transcript_available (bool):
            Whether a normalized timestamped transcript is available.
        dense_sampling_limit_seconds (int):
            Maximum video duration eligible for dense adaptive multimodal sampling.
        segmented_threshold_seconds (int):
            Threshold above which segmented multimodal processing is recommended.

    Processing:
        1. Validate that duration (when known) is non-negative and thresholds are positive.
        2. If video media is available:
           - Return ADAPTIVE_MULTIMODAL when duration is unknown.
           - Return DENSE_ADAPTIVE_MULTIMODAL when duration <= dense limit.
           - Return ADAPTIVE_MULTIMODAL when duration <= segmented threshold.
           - Return SEGMENTED_MULTIMODAL for longer videos.
        3. Otherwise return TRANSCRIPT_ONLY if a transcript exists.
        4. Otherwise return UNAVAILABLE.

    Output:
        ProcessingStrategy:
            Typed enum recommending the Module 4 processing strategy.

    Edge Cases Considered:
        - Unknown duration is represented as None instead of being assumed to be zero.
        - Negative duration raises ValueError.
        - Non-positive threshold values raise ValueError.
    """
    if duration_seconds is not None and duration_seconds < 0:
        raise ValueError("Duration cannot be negative.")
    if dense_sampling_limit_seconds <= 0 or segmented_threshold_seconds <= 0:
        raise ValueError("Sampling and segmented thresholds must be positive.")

    if media_available:
        if duration_seconds is None:
            return ProcessingStrategy.ADAPTIVE_MULTIMODAL
        if duration_seconds <= dense_sampling_limit_seconds:
            return ProcessingStrategy.DENSE_ADAPTIVE_MULTIMODAL
        if duration_seconds <= segmented_threshold_seconds:
            return ProcessingStrategy.ADAPTIVE_MULTIMODAL
        return ProcessingStrategy.SEGMENTED_MULTIMODAL

    if transcript_available:
        return ProcessingStrategy.TRANSCRIPT_ONLY

    return ProcessingStrategy.UNAVAILABLE


def select_processing_strategy(
    resource_type: ResourceType,
    duration_seconds: float | None = None,
    media_available: bool = True,
    transcript_available: bool = False,
    dense_sampling_limit_seconds: int = 300,
    segmented_threshold_seconds: int = 1200,
) -> ProcessingStrategy:
    """
    Input:
        resource_type (ResourceType):
            Logical resource category.
        duration_seconds (float | None):
            Optional video duration in seconds.
        media_available (bool):
            Whether local media is stored (for video/YouTube resources).
        transcript_available (bool):
            Whether a transcript artifact exists.
        dense_sampling_limit_seconds (int):
            Dense sampling cutoff in seconds.
        segmented_threshold_seconds (int):
            Segmented processing cutoff in seconds.

    Processing:
        1. Map document, image, audio, text, markdown, and website resources directly
           to their Module 4 strategies.
        2. Delegate VIDEO and YOUTUBE resources to `select_video_processing_strategy()`.

    Output:
        ProcessingStrategy:
            Recommended downstream Module 4 processing strategy.

    Edge Cases Considered:
        - Uses identical video strategy rules for uploaded videos and acquired YouTube videos.
    """
    direct_map = {
        ResourceType.PDF: ProcessingStrategy.DOCUMENT_PROCESSING,
        ResourceType.IMAGE: ProcessingStrategy.IMAGE_PROCESSING,
        ResourceType.AUDIO: ProcessingStrategy.AUDIO_TRANSCRIPTION,
        ResourceType.TEXT: ProcessingStrategy.TEXT_PROCESSING,
        ResourceType.MARKDOWN: ProcessingStrategy.TEXT_PROCESSING,
        ResourceType.WEBSITE: ProcessingStrategy.WEBSITE_PROCESSING,
    }
    if resource_type in direct_map:
        return direct_map[resource_type]

    return select_video_processing_strategy(
        duration_seconds=duration_seconds,
        media_available=media_available,
        transcript_available=transcript_available,
        dense_sampling_limit_seconds=dense_sampling_limit_seconds,
        segmented_threshold_seconds=segmented_threshold_seconds,
    )
