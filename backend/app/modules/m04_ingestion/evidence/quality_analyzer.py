"""Evidence quality evaluation and SourceArtifact builder helpers."""

from __future__ import annotations

import uuid

from backend.app.modules.m04_ingestion.enums import (
    ConfidenceType,
    EvidenceModality,
    EvidenceQualityState,
)
from backend.app.modules.m04_ingestion.schemas import SourceArtifact


def evaluate_evidence_quality(
    text: str | None,
    has_limitations: bool = False,
    confidence: float | None = None,
) -> EvidenceQualityState:
    """
    Input:
        text (str | None):
            Extracted text or visual description payload.
        has_limitations (bool):
            Whether extraction reported partial/missing signals.
        confidence (float | None):
            Optional provider confidence score in `[0.0, 1.0]`.

    Processing:
        1. Return UNOBSERVABLE if text is empty or whitespace-only.
        2. Return LOW_CONFIDENCE if numeric confidence is known and below 0.5.
        3. Return PARTIAL if limitations were recorded.
        4. Otherwise return AVAILABLE.

    Output:
        EvidenceQualityState:
            Honest quality classification for the artifact.

    Edge Cases Considered:
        - Missing confidence (`None`) is never fabricated or treated as zero.
    """
    if not text or not text.strip():
        return EvidenceQualityState.UNOBSERVABLE
    if confidence is not None and confidence < 0.5:
        return EvidenceQualityState.LOW_CONFIDENCE
    if has_limitations:
        return EvidenceQualityState.PARTIAL
    return EvidenceQualityState.AVAILABLE


def build_source_artifact(
    resource_id: uuid.UUID,
    resource_version_id: uuid.UUID,
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    artifact_type: str,
    modality: EvidenceModality,
    source_locator: str,
    extraction_method: str,
    provider_name: str,
    original_text: str | None = None,
    visual_description: str | None = None,
    page_number: int | None = None,
    start_timestamp_ms: int | None = None,
    end_timestamp_ms: int | None = None,
    frame_ids: list[str] | None = None,
    confidence: float | None = None,
    confidence_type: ConfidenceType = ConfidenceType.UNAVAILABLE,
    limitations: list[str] | None = None,
    processing_version: str = "m04-v1.0.0",
) -> SourceArtifact:
    """
    Input:
        resource_id (uuid.UUID):
            Logical parent resource ID.
        resource_version_id (uuid.UUID):
            Resource version ID.
        learner_id (uuid.UUID):
            Owning learner ID.
        goal_id (uuid.UUID):
            Associated learning goal ID.
        artifact_type (str):
            Artifact category label (e.g., `'text_block'`, `'transcript_segment'`).
        modality (EvidenceModality):
            Source modality enum.
        source_locator (str):
            Human-readable provenance pointer (e.g., `'page:1'`, `'ts:42000-45000'`).
        extraction_method (str):
            Name of extraction method used.
        provider_name (str):
            Provider or library name.
        original_text (str | None):
            Optional original-language extracted text.
        visual_description (str | None):
            Optional model-inferred visual description.
        page_number (int | None):
            Optional 1-indexed page reference.
        start_timestamp_ms (int | None):
            Optional start timestamp in milliseconds.
        end_timestamp_ms (int | None):
            Optional end timestamp in milliseconds.
        frame_ids (list[str] | None):
            Optional associated reference frame IDs.
        confidence (float | None):
            Optional genuine provider confidence score.
        confidence_type (ConfidenceType):
            Source type of the confidence value.
        limitations (list[str] | None):
            Optional list of extraction limitations.
        processing_version (str):
            Ingestion pipeline version tag.

    Processing:
        1. Compute honest `evidence_quality` using `evaluate_evidence_quality()`.
        2. Generate a unique `artifact_id` prefixed with `art_`.
        3. Construct and return a validated `SourceArtifact`.

    Output:
        SourceArtifact:
            Normalized, provenance-tagged evidence artifact.

    Edge Cases Considered:
        - Preserves `confidence=None` when no genuine score is provided.
    """
    lims = list(limitations or [])
    body = original_text or visual_description
    quality = evaluate_evidence_quality(body, has_limitations=bool(lims), confidence=confidence)
    return SourceArtifact(
        artifact_id=f"art_{uuid.uuid4().hex[:16]}",
        resource_id=resource_id,
        resource_version_id=resource_version_id,
        learner_id=learner_id,
        goal_id=goal_id,
        artifact_type=artifact_type,
        modality=modality,
        original_text=original_text,
        visual_description=visual_description,
        source_locator=source_locator,
        page_number=page_number,
        start_timestamp_ms=start_timestamp_ms,
        end_timestamp_ms=end_timestamp_ms,
        frame_ids=list(frame_ids or []),
        extraction_method=extraction_method,
        provider_name=provider_name,
        confidence=confidence,
        confidence_type=confidence_type,
        evidence_quality=quality,
        limitations=lims,
        processing_version=processing_version,
    )
