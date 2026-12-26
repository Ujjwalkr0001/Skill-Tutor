"""Pydantic v2 contracts for chunks, knowledge units, manifests, and change sets."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from backend.app.modules.m05_knowledge.enums import (
    CoverageStatus,
    IndexStatus,
    InstructionalRole,
    KnowledgeRelationshipType,
    KnowledgeType,
)


def _utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return the current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp.

    Edge Cases Considered:
        - Uses timezone-aware UTC instead of naive datetime.
    """
    return datetime.now(UTC)


class KnowledgeChunk(BaseModel):
    """Context-aware semantic or procedure-aware chunk preserving hierarchy."""

    chunk_id: str
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    chunk_type: KnowledgeType = KnowledgeType.EXPLANATION
    title: str | None = None
    original_text: str
    normalized_text: str
    enriched_text: str
    language: str | None = None
    parent_chunk_id: str | None = None
    previous_chunk_id: str | None = None
    next_chunk_id: str | None = None
    source_artifact_ids: list[str] = Field(default_factory=list)
    source_locators: list[str] = Field(default_factory=list)
    page_number: int | None = None
    start_timestamp_ms: int | None = None
    end_timestamp_ms: int | None = None
    candidate_preconditions: list[str] = Field(default_factory=list)
    candidate_expected_outcomes: list[str] = Field(default_factory=list)
    validation_status: str = "UNVALIDATED_CANDIDATE"


class VerificationEvidenceMetadata(BaseModel):
    """Metadata describing available evidence for future dynamic verification planners."""

    available_modalities: list[str] = Field(default_factory=list)
    available_feature_types: list[str] = Field(default_factory=list)
    available_reference_measurements: bool = False
    available_temporal_evidence: bool = False
    available_procedural_evidence: bool = False
    available_functional_evidence: bool = False
    candidate_verification_objectives: list[str] = Field(default_factory=list)
    source_stated_constraints: list[str] = Field(default_factory=list)
    measurement_units: list[str] = Field(default_factory=list)
    calibration_status: str = "NOT_APPLICABLE"
    required_evidence_gaps: list[str] = Field(default_factory=list)
    evidence_limitations: list[str] = Field(default_factory=list)


class MultimodalKnowledgeUnit(BaseModel):
    """Primary downstream knowledge representation linking text, visuals, and features."""

    knowledge_unit_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    knowledge_type: KnowledgeType
    title: str
    original_text: str
    normalized_text: str
    semantic_summary: str | None = None
    language: str | None = None
    content_hash: str
    parent_unit_id: str | None = None
    related_unit_ids: list[str] = Field(default_factory=list)
    text_chunk_ids: list[str] = Field(default_factory=list)
    source_artifact_ids: list[str] = Field(default_factory=list)
    reference_frame_ids: list[str] = Field(default_factory=list)
    reference_feature_state_ids: list[str] = Field(default_factory=list)
    aligned_evidence_group_ids: list[str] = Field(default_factory=list)
    procedural_candidate_ids: list[str] = Field(default_factory=list)
    source_references: list[str] = Field(default_factory=list)
    candidate_preconditions: list[str] = Field(default_factory=list)
    candidate_outcomes: list[str] = Field(default_factory=list)
    candidate_prerequisites: list[str] = Field(default_factory=list)
    instructional_roles: list[InstructionalRole] = Field(default_factory=list)
    verification_evidence_metadata: VerificationEvidenceMetadata = Field(
        default_factory=VerificationEvidenceMetadata
    )
    is_active: bool = True
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)
    processing_version: str = "m05-v1.0.0"
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)


class KnowledgeRelationship(BaseModel):
    """Candidate duplicate, alternative, or contradiction relationship."""

    source_unit_id: str
    target_unit_id: str
    relationship_type: KnowledgeRelationshipType
    similarity_score: float = Field(..., ge=-1.0, le=1.0)
    classification_method: str
    notes: str = ""


class KnowledgeCoverageReport(BaseModel):
    """Preliminary coverage report across a learner's goal knowledge units."""

    goal_id: uuid.UUID
    total_units: int
    available_types: list[str] = Field(default_factory=list)
    available_roles: list[str] = Field(default_factory=list)
    potential_gaps: list[str] = Field(default_factory=list)
    coverage_status: CoverageStatus
    limitations: list[str] = Field(default_factory=list)


class IndexManifest(BaseModel):
    """Metadata manifest tracking a published FAISS index generation."""

    index_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    index_type: str = "text_flat_ip"
    embedding_model: str
    embedding_model_version: str
    embedding_dimension: int
    normalization_method: str = "l2"
    generation: int
    vector_count: int
    storage_key: str
    checksum: str
    status: IndexStatus = IndexStatus.PUBLISHED
    created_at: datetime = Field(default_factory=_utc_now)


class KnowledgeChangeSet(BaseModel):
    """Durable incremental change event consumed by future Modules 6 and 7."""

    change_set_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    added_knowledge_unit_ids: list[str] = Field(default_factory=list)
    updated_knowledge_unit_ids: list[str] = Field(default_factory=list)
    removed_knowledge_unit_ids: list[str] = Field(default_factory=list)
    potential_duplicate_relationships: list[KnowledgeRelationship] = Field(default_factory=list)
    potential_contradiction_relationships: list[KnowledgeRelationship] = Field(default_factory=list)
    index_version: int = 1
    processing_version: str = "m05-v1.0.0"
    created_at: datetime = Field(default_factory=_utc_now)


class KnowledgeSearchResult(BaseModel):
    """Single ranked retrieval hit returned by semantic search."""

    knowledge_unit: MultimodalKnowledgeUnit
    score: float
    index_generation: int


class KnowledgeProcessingResult(BaseModel):
    """Summary output returned after executing the Module 5 pipeline."""

    learner_id: uuid.UUID
    goal_id: uuid.UUID
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    chunk_count: int
    knowledge_unit_count: int
    duplicate_count: int
    contradiction_count: int
    index_generation: int
    change_set_id: str
    timings_ms: dict[str, float] = Field(default_factory=dict)
    processing_version: str = "m05-v1.0.0"
