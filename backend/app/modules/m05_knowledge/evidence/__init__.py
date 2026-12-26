"""Knowledge unit builder, evidence linker, and verification evidence metadata."""

from __future__ import annotations

import hashlib
import uuid

from backend.app.modules.m04_ingestion.schemas import SourceArtifact
from backend.app.modules.m05_knowledge.enums import InstructionalRole, KnowledgeType
from backend.app.modules.m05_knowledge.schemas import (
    KnowledgeChunk,
    MultimodalKnowledgeUnit,
    VerificationEvidenceMetadata,
)


def calculate_knowledge_content_hash(normalized_text: str) -> str:
    """
    Input:
        normalized_text (str):
            Normalized text content of a knowledge unit.

    Processing:
        1. Encode `normalized_text` as UTF-8 and compute SHA-256 hex digest.

    Output:
        str:
            64-character SHA-256 content hash for exact duplicate detection.

    Edge Cases Considered:
        - Preserves case/operator/negation differences accurately.
    """
    return hashlib.sha256(normalized_text.encode()).hexdigest()


def classify_instructional_roles(knowledge_type: KnowledgeType) -> list[InstructionalRole]:
    """
    Input:
        knowledge_type (KnowledgeType):
            Primary semantic category of the knowledge unit.

    Processing:
        1. Map knowledge type to one or more appropriate pedagogical roles.

    Output:
        list[InstructionalRole]:
            Roles supporting future adaptive teaching and curriculum retrieval.

    Edge Cases Considered:
        - Falls back to `[InstructionalRole.EXPLANATORY]` for unmapped types.
    """
    mapping: dict[KnowledgeType, list[InstructionalRole]] = {
        KnowledgeType.CONCEPT: [InstructionalRole.FOUNDATIONAL],
        KnowledgeType.DEFINITION: [InstructionalRole.FOUNDATIONAL],
        KnowledgeType.EXPLANATION: [InstructionalRole.EXPLANATORY],
        KnowledgeType.PROCEDURAL_STEP: [
            InstructionalRole.PRACTICE,
            InstructionalRole.DEMONSTRATIVE,
        ],
        KnowledgeType.PROCEDURE: [InstructionalRole.PRACTICE],
        KnowledgeType.REFERENCE_DEMONSTRATION: [InstructionalRole.DEMONSTRATIVE],
        KnowledgeType.WORKED_EXAMPLE: [InstructionalRole.DEMONSTRATIVE, InstructionalRole.PRACTICE],
        KnowledgeType.FORMULA: [InstructionalRole.EXPLANATORY, InstructionalRole.PRACTICE],
        KnowledgeType.SAFETY_WARNING: [InstructionalRole.REMEDIAL, InstructionalRole.FOUNDATIONAL],
        KnowledgeType.COMMON_MISTAKE: [InstructionalRole.REMEDIAL],
        KnowledgeType.CORRECTION: [InstructionalRole.REMEDIAL],
        KnowledgeType.ASSESSMENT: [InstructionalRole.ASSESSMENT],
    }
    return mapping.get(knowledge_type, [InstructionalRole.EXPLANATORY])


def build_verification_evidence_metadata(
    chunk: KnowledgeChunk,
    artifacts: list[SourceArtifact],
) -> VerificationEvidenceMetadata:
    """
    Input:
        chunk (KnowledgeChunk):
            Source knowledge chunk.
        artifacts (list[SourceArtifact]):
            Linked Module 4 SourceArtifacts providing evidence.

    Processing:
        1. Collect distinct modalities from linked artifacts.
        2. Detect procedural, functional (formulas/code), and temporal evidence flags.
        3. Record explicit evidence gaps when live learner observation is not yet present.

    Output:
        VerificationEvidenceMetadata:
            Evidence inventory prepared for Module 8 dynamic verification planning.

    Edge Cases Considered:
        - Does not fabricate reference measurements when none exist.
    """
    modalities = sorted({a.modality.value for a in artifacts})
    has_temporal = any(a.start_timestamp_ms is not None for a in artifacts)
    has_procedural = chunk.chunk_type in (
        KnowledgeType.PROCEDURAL_STEP,
        KnowledgeType.PROCEDURE,
    )
    has_functional = chunk.chunk_type in (KnowledgeType.FORMULA, KnowledgeType.CODE_EXAMPLE)
    gaps: list[str] = ["Actual learner observed state not yet captured."]
    if not any(a.frame_ids for a in artifacts):
        gaps.append("No visual reference frames linked.")

    return VerificationEvidenceMetadata(
        available_modalities=modalities,
        available_reference_measurements=False,
        available_temporal_evidence=has_temporal,
        available_procedural_evidence=has_procedural,
        available_functional_evidence=has_functional,
        candidate_verification_objectives=(
            [f"Verify learner performs: {chunk.normalized_text[:120]}"]
            if has_procedural or has_functional
            else []
        ),
        calibration_status="NOT_APPLICABLE",
        required_evidence_gaps=gaps,
    )


def build_multimodal_knowledge_unit(
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    chunk: KnowledgeChunk,
    source_artifacts: list[SourceArtifact],
    processing_version: str = "m05-v1.0.0",
) -> MultimodalKnowledgeUnit:
    """
    Input:
        learner_id (uuid.UUID):
            Owning learner ID.
        goal_id (uuid.UUID):
            Associated learning goal ID.
        chunk (KnowledgeChunk):
            Normalized semantic or procedural chunk.
        source_artifacts (list[SourceArtifact]):
            Module 4 artifacts linked to `chunk`.
        processing_version (str):
            Pipeline version identifier.

    Processing:
        1. Compute exact content hash from `chunk.normalized_text`.
        2. Gather linked frame IDs, artifact IDs, and source locators without copying
           binary payloads.
        3. Classify instructional roles and build `VerificationEvidenceMetadata`.
        4. Construct and return `MultimodalKnowledgeUnit`.

    Output:
        MultimodalKnowledgeUnit:
            Structured, provenance-linked downstream knowledge unit.

    Edge Cases Considered:
        - Preserves empty lists rather than fabricating missing visual references.
    """
    linked_map = {a.artifact_id: a for a in source_artifacts}
    linked = [linked_map[aid] for aid in chunk.source_artifact_ids if aid in linked_map]
    frame_ids = sorted({fid for art in linked for fid in art.frame_ids})
    title = chunk.title or chunk.normalized_text.splitlines()[0][:80]
    verification = build_verification_evidence_metadata(chunk, linked)

    return MultimodalKnowledgeUnit(
        knowledge_unit_id=f"ku_{uuid.uuid4().hex[:16]}",
        learner_id=learner_id,
        goal_id=goal_id,
        resource_id=chunk.resource_id,
        resource_version_id=chunk.resource_version_id,
        knowledge_type=chunk.chunk_type,
        title=title,
        original_text=chunk.original_text,
        normalized_text=chunk.normalized_text,
        language=chunk.language,
        content_hash=calculate_knowledge_content_hash(chunk.normalized_text),
        text_chunk_ids=[chunk.chunk_id],
        source_artifact_ids=list(chunk.source_artifact_ids),
        reference_frame_ids=frame_ids,
        source_references=list(chunk.source_locators),
        candidate_preconditions=list(chunk.candidate_preconditions),
        candidate_outcomes=list(chunk.candidate_expected_outcomes),
        instructional_roles=classify_instructional_roles(chunk.chunk_type),
        verification_evidence_metadata=verification,
        processing_version=processing_version,
    )
