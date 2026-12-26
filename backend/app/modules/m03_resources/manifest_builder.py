"""Unified ResourceManifest / VideoProcessingInput builder for Module 4 handoff."""

from __future__ import annotations

from backend.app.modules.m03_resources.enums import ArtifactType
from backend.app.modules.m03_resources.models import (
    MediaMetadata,
    Resource,
    ResourceArtifact,
    ResourceVersion,
)
from backend.app.modules.m03_resources.schemas import Resolution, VideoProcessingInput


def assemble_resource_manifest(
    resource: Resource,
    version: ResourceVersion,
    media_metadata: MediaMetadata | None,
    artifacts: list[ResourceArtifact],
) -> VideoProcessingInput:
    """
    Input:
        resource (Resource):
            Parent logical resource entity (uploaded video or YouTube video).
        version (ResourceVersion):
            Target version snapshot.
        media_metadata (MediaMetadata | None):
            Optional technical media metadata.
        artifacts (list[ResourceArtifact]):
            Stored artifacts belonging to `version`.

    Processing:
        1. Locate video media artifact (`VIDEO_MEDIA` or `ORIGINAL_FILE` for uploads)
           and normalized transcript artifact (`TRANSCRIPT`).
        2. Build `Resolution` only when both width and height are known.
        3. Recommend `requires_speech_to_text=True` when audio/video media exists
           without an acquired transcript.
        4. Assemble provenance metadata and known acquisition limitations.

    Output:
        VideoProcessingInput:
            Unified downstream processing contract shared identically by uploaded
            and acquired YouTube videos.

    Edge Cases Considered:
        - Preserves None for unknown duration, FPS, or resolution instead of fabricating zeros.
        - Handles video-only, transcript-only, both-available, and neither-available states.
    """
    video_artifact = next(
        (
            a
            for a in artifacts
            if a.artifact_type in (ArtifactType.VIDEO_MEDIA, ArtifactType.ORIGINAL_FILE)
        ),
        None,
    )
    transcript_artifact = next(
        (a for a in artifacts if a.artifact_type == ArtifactType.TRANSCRIPT),
        None,
    )

    media_available = video_artifact is not None
    transcript_available = transcript_artifact is not None

    has_audio = media_metadata.has_audio if media_metadata is not None else None
    requires_stt = media_available and (has_audio is not False) and not transcript_available

    resolution = None
    if (
        media_metadata is not None
        and media_metadata.width is not None
        and media_metadata.height is not None
    ):
        resolution = Resolution(width=media_metadata.width, height=media_metadata.height)

    provenance = {
        "resource_type": resource.resource_type.value,
        "external_video_id": resource.external_video_id,
        "original_filename": resource.original_filename,
        "metadata_source": media_metadata.metadata_source if media_metadata else None,
        "video_acquisition_method": video_artifact.acquisition_method if video_artifact else None,
        "transcript_acquisition_method": (
            transcript_artifact.acquisition_method if transcript_artifact else None
        ),
    }

    return VideoProcessingInput(
        resource_id=resource.resource_id,
        resource_version_id=version.version_id,
        learner_id=resource.learner_id,
        goal_id=resource.goal_id,
        resource_type=resource.resource_type,
        source_url=resource.normalized_url or resource.original_url,
        media_available=media_available,
        transcript_available=transcript_available,
        video_storage_key=video_artifact.storage_key if video_artifact else None,
        transcript_storage_key=transcript_artifact.storage_key if transcript_artifact else None,
        duration_seconds=media_metadata.duration_seconds if media_metadata else None,
        resolution=resolution,
        fps=media_metadata.fps if media_metadata else None,
        has_audio=has_audio,
        transcript_language=transcript_artifact.language if transcript_artifact else None,
        requires_speech_to_text=requires_stt,
        processing_strategy=version.processing_strategy,
        acquisition_status=version.acquisition_status,
        ingestion_status=version.ingestion_status,
        provenance=provenance,
        known_limitations=list(version.limitations),
    )
