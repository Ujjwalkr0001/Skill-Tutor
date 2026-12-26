"""Modality routing helper mapping Module 3 manifests to ingestion handlers."""

from __future__ import annotations

from backend.app.modules.m03_resources.enums import ResourceType
from backend.app.modules.m03_resources.schemas import VideoProcessingInput


def route_resource_modality(manifest: VideoProcessingInput) -> str:
    """
    Input:
        manifest (VideoProcessingInput):
            Unified resource handoff manifest produced by Module 3.

    Processing:
        1. Route PDF to `'document'`, IMAGE to `'image'`, AUDIO to `'audio'`.
        2. Route TEXT and MARKDOWN to `'text'`, WEBSITE to `'website'`.
        3. Route both VIDEO and YOUTUBE to `'video'` (shared pipeline) when media
           exists; route transcript-only YouTube to `'transcript_only'`.

    Output:
        str:
            Logical modality route identifier.

    Edge Cases Considered:
        - Ensures uploaded videos and acquired YouTube videos share the exact same
          `'video'` ingestion pipeline.
        - Returns `'unavailable'` when a video/YouTube resource has neither media nor transcript.
    """
    rtype = manifest.resource_type
    if rtype == ResourceType.PDF:
        return "document"
    if rtype == ResourceType.IMAGE:
        return "image"
    if rtype == ResourceType.AUDIO:
        return "audio"
    if rtype in (ResourceType.TEXT, ResourceType.MARKDOWN):
        return "text"
    if rtype == ResourceType.WEBSITE:
        return "website"
    if rtype in (ResourceType.VIDEO, ResourceType.YOUTUBE):
        if manifest.media_available:
            return "video"
        if manifest.transcript_available:
            return "transcript_only"
        return "unavailable"
    return "unsupported"
