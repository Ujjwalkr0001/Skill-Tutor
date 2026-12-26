"""Timestamp- and page-based multimodal evidence alignment."""

from __future__ import annotations

import uuid

from backend.app.modules.m04_ingestion.schemas import (
    AlignedEvidenceGroup,
    ReferenceFrame,
    SourceArtifact,
)


def align_transcript_with_frames(
    resource_version_id: uuid.UUID,
    transcript_artifacts: list[SourceArtifact],
    frames: list[ReferenceFrame],
    tolerance_ms: int = 2000,
) -> list[AlignedEvidenceGroup]:
    """
    Input:
        resource_version_id (uuid.UUID):
            Target resource version ID.
        transcript_artifacts (list[SourceArtifact]):
            Timestamped audio/caption SourceArtifacts.
        frames (list[ReferenceFrame]):
            Extracted reference frames with `timestamp_ms`.
        tolerance_ms (int):
            Padding window before/after each segment to capture before/after frames.

    Processing:
        1. For each transcript artifact with start/end timestamps, find all frames
           whose timestamp falls inside `[start_ms - tolerance_ms, end_ms + tolerance_ms]`.
        2. Record limitations when no matching frames exist or timestamps are missing.
        3. Return ordered AlignedEvidenceGroup records.

    Output:
        list[AlignedEvidenceGroup]:
            Aligned groups connecting spoken instructions to candidate reference frames.

    Edge Cases Considered:
        - Handles missing frames (transcript-only) and missing timestamps honestly.
        - Never assumes exact click/action synchronization without noting uncertainty.
    """
    groups: list[AlignedEvidenceGroup] = []
    for idx, art in enumerate(transcript_artifacts, start=1):
        start_ms = art.start_timestamp_ms
        end_ms = art.end_timestamp_ms if art.end_timestamp_ms is not None else start_ms
        limitations: list[str] = []

        matched_frames: list[str] = []
        if start_ms is None:
            limitations.append("Transcript segment lacks start timestamp; frame alignment skipped.")
            method = "unaligned_missing_timestamp"
            confidence = None
        else:
            window_start = max(0, start_ms - tolerance_ms)
            window_end = (end_ms if end_ms is not None else start_ms) + tolerance_ms
            matched_frames = [
                f.frame_id
                for f in frames
                if window_start <= f.timestamp_ms <= window_end
            ]
            if matched_frames:
                method = "timestamp_overlap"
                confidence = 0.75
            else:
                method = "transcript_only"
                confidence = None
                limitations.append("No reference frames available within alignment window.")

        groups.append(
            AlignedEvidenceGroup(
                evidence_group_id=f"group_{idx:04d}",
                resource_version_id=resource_version_id,
                artifact_ids=[art.artifact_id],
                frame_ids=matched_frames,
                start_timestamp_ms=start_ms,
                end_timestamp_ms=end_ms,
                alignment_method=method,
                alignment_confidence=confidence,
                limitations=limitations,
            )
        )
    return groups


def associate_document_text_with_images(
    resource_version_id: uuid.UUID,
    text_artifacts: list[SourceArtifact],
    image_artifacts: list[SourceArtifact],
) -> list[AlignedEvidenceGroup]:
    """
    Input:
        resource_version_id (uuid.UUID):
            Target resource version ID.
        text_artifacts (list[SourceArtifact]):
            Document text artifacts with optional `page_number`.
        image_artifacts (list[SourceArtifact]):
            Embedded document image artifacts with optional `page_number`.

    Processing:
        1. Group image artifacts by `page_number`.
        2. Associate each text artifact with images sharing the same page number.

    Output:
        list[AlignedEvidenceGroup]:
            Page-aligned document evidence groups.

    Edge Cases Considered:
        - Works cleanly when a PDF contains text only without screenshots.
    """
    images_by_page: dict[int, list[str]] = {}
    for img in image_artifacts:
        if img.page_number is not None:
            images_by_page.setdefault(img.page_number, []).append(img.artifact_id)

    groups: list[AlignedEvidenceGroup] = []
    for idx, txt in enumerate(text_artifacts, start=1):
        matched_imgs = (
            images_by_page.get(txt.page_number, []) if txt.page_number is not None else []
        )
        groups.append(
            AlignedEvidenceGroup(
                evidence_group_id=f"doc_group_{idx:04d}",
                resource_version_id=resource_version_id,
                artifact_ids=[txt.artifact_id, *matched_imgs],
                alignment_method="page_number_match" if matched_imgs else "text_only",
                alignment_confidence=1.0 if matched_imgs else None,
                limitations=(
                    [] if matched_imgs else ["No embedded image present on this page."]
                ),
            )
        )
    return groups
