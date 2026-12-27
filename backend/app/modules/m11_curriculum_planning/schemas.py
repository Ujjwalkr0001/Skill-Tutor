"""Typed Pydantic schemas for Module 11 evaluation, competencies, coverage, and curriculum."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EvidenceCategory(StrEnum):
    """Instructional role of evidence extracted from a selected resource."""

    CONCEPTUAL_EXPLANATION = "conceptual_explanation"
    PROCEDURAL_INSTRUCTION = "procedural_instruction"
    WORKED_EXAMPLE = "worked_example"
    PRACTICAL_DEMONSTRATION = "practical_demonstration"
    INTERMEDIATE_ACTION_STATE = "intermediate_action_state"
    COMPLETED_OUTCOME = "completed_outcome"
    COMMON_MISTAKE = "common_mistake"
    CORRECTIVE_DEMONSTRATION = "corrective_demonstration"
    ASSESSMENT_EXAMPLE = "assessment_example"
    EXPLICIT_SUCCESS_CRITERION = "explicit_success_criterion"
    ACCEPTABLE_VARIATION = "acceptable_variation"
    SAFETY_CONSTRAINT = "safety_constraint"


class CoverageStatus(StrEnum):
    """Evidence coverage state for each discovered competency."""

    SUPPORTED = "SUPPORTED"
    PARTIALLY_SUPPORTED = "PARTIALLY_SUPPORTED"
    MISSING_EVIDENCE = "MISSING_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"


class EvidenceLevel(StrEnum):
    """Distinguishes discovery metadata from actual acquired and ingested content."""

    DISCOVERY_METADATA = "DISCOVERY_METADATA"
    ACQUIRED_CONTENT = "ACQUIRED_CONTENT"
    INGESTED_CONTENT = "INGESTED_CONTENT"
    SOURCE_GROUNDED_INSTRUCTION = "SOURCE_GROUNDED_INSTRUCTION"
    VALIDATED_REFERENCE_CANDIDATE = "VALIDATED_REFERENCE_CANDIDATE"


class AcquisitionState(StrEnum):
    """Explicit content acquisition state separate from discovery search results."""

    DISCOVERED = "DISCOVERED"
    ACQUISITION_PENDING = "ACQUISITION_PENDING"
    ACQUIRED = "ACQUIRED"
    PARTIALLY_ACQUIRED = "PARTIALLY_ACQUIRED"
    METADATA_ONLY = "METADATA_ONLY"
    ACQUISITION_BLOCKED = "ACQUISITION_BLOCKED"
    ACQUISITION_FAILED = "ACQUISITION_FAILED"


class SemanticRankingBreakdown(BaseModel):
    """Component scores explaining hybrid semantic + lexical resource ranking."""

    semantic_relevance: float = Field(ge=0.0, le=1.0)
    lexical_relevance: float = Field(ge=0.0, le=1.0)
    competency_relevance: float = Field(ge=0.0, le=1.0)
    combined_score: float = Field(ge=0.0, le=1.0)
    in_review_band: bool = False
    ranking_method: str = "hybrid_lexical_morphological"
    reasons: list[str] = Field(default_factory=list)


class SupplementaryRoundRecord(BaseModel):
    """Auditable trace of a single bounded supplementary discovery round."""

    round_number: int
    missing_before: list[str] = Field(default_factory=list)
    newly_discovered_count: int = 0
    acquired_count: int = 0
    ingested_count: int = 0
    remaining_gaps: list[str] = Field(default_factory=list)
    termination_reason: str = ""


class ResourceEvaluationResult(BaseModel):
    """Multi-dimensional quality and eligibility evaluation for a single resource candidate."""

    candidate_id: str
    canonical_url: str
    title: str
    provider: str
    relevance_score: float = Field(ge=0.0, le=1.0)
    source_reliability_score: float = Field(ge=0.0, le=1.0)
    learner_suitability_score: float = Field(ge=0.0, le=1.0)
    teaching_coverage_score: float = Field(ge=0.0, le=1.0)
    verification_evidence_score: float = Field(ge=0.0, le=1.0)
    acquisition_feasibility_score: float = Field(ge=0.0, le=1.0)
    acquisition_state: AcquisitionState = AcquisitionState.DISCOVERED
    ranking_breakdown: SemanticRankingBreakdown | None = None
    needs_review: bool = False
    eligible: bool = True
    mandatory_failure_reasons: list[str] = Field(default_factory=list)
    evaluation_reasons: list[str] = Field(default_factory=list)
    evidence_categories: list[EvidenceCategory] = Field(default_factory=list)
    is_duplicate_of: str | None = None
    disclaimer: str = (
        "Heuristic/LLM-assisted ratings are uncalibrated ordinal scores, not probabilities."
    )


class ClassifiedEvidenceItem(BaseModel):
    """Single source-grounded instructional evidence record."""

    evidence_id: str = Field(default_factory=lambda: f"ev_{uuid.uuid4().hex[:8]}")
    candidate_id: str
    category: EvidenceCategory
    evidence_level: EvidenceLevel = EvidenceLevel.DISCOVERY_METADATA
    artifact_id: str | None = None
    knowledge_unit_id: str | None = None
    summary: str
    explicit_in_source: bool = True
    source_ref: str = ""
    limitations: list[str] = Field(default_factory=list)


class DiscoveredCompetency(BaseModel):
    """Consolidated competency discovered from resources with strict provenance."""

    competency_id: str
    name: str
    description: str
    difficulty_level: str = "beginner"
    supporting_concepts: list[str] = Field(default_factory=list)
    prerequisite_ids: list[str] = Field(default_factory=list)
    optional_prerequisite_ids: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    source_candidate_ids: list[str] = Field(default_factory=list)
    has_contradiction: bool = False
    contradiction_notes: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)


class CompetencyCoverageItem(BaseModel):
    """Coverage status for a single competency separating explanation vs. assessment."""

    competency_id: str
    competency_name: str
    status: CoverageStatus
    has_conceptual_evidence: bool = False
    has_practical_demonstration: bool = False
    has_assessment_evidence: bool = False
    supporting_candidate_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class CurriculumCoverageReport(BaseModel):
    """Aggregate coverage report driving bounded supplementary discovery."""

    required_competencies: list[str] = Field(default_factory=list)
    covered_competencies: list[str] = Field(default_factory=list)
    partially_covered_competencies: list[str] = Field(default_factory=list)
    missing_competencies: list[str] = Field(default_factory=list)
    conflicting_competencies: list[str] = Field(default_factory=list)
    missing_demonstrations: list[str] = Field(default_factory=list)
    missing_assessments: list[str] = Field(default_factory=list)
    items: list[CompetencyCoverageItem] = Field(default_factory=list)


class PracticalStepSpec(BaseModel):
    """Single actionable step inside a practical task (conceptual expected outcome only)."""

    step_id: str
    instruction: str
    expected_outcome_description: str
    common_mistakes: list[str] = Field(default_factory=list)


class PracticalTaskSpec(BaseModel):
    """Task specification consumed by Module 12 for multimodal outcome planning."""

    task_id: str
    title: str
    objective: str
    instructions: list[str] = Field(default_factory=list)
    required_concepts: list[str] = Field(default_factory=list)
    required_tools: list[str] = Field(default_factory=list)
    steps: list[PracticalStepSpec] = Field(default_factory=list)
    expected_outcome_description: str
    intermediate_outcome_descriptions: list[str] = Field(default_factory=list)
    source_stated_success_criteria: list[str] = Field(default_factory=list)
    acceptable_alternatives: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    assessment_requirements: list[str] = Field(default_factory=list)
    potential_evidence_requirements: list[str] = Field(default_factory=list)


class LessonSpec(BaseModel):
    """Teachable lesson unit with strict prerequisite and source-grounding references."""

    lesson_id: str
    title: str
    learning_objective: str
    target_competency_ids: list[str] = Field(default_factory=list)
    prerequisite_concept_ids: list[str] = Field(default_factory=list)
    source_candidate_ids: list[str] = Field(default_factory=list)
    explanation_strategy: str = "step_by_step_guided"
    demonstration_candidate_ids: list[str] = Field(default_factory=list)
    practical_tasks: list[PracticalTaskSpec] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    assessment_objectives: list[str] = Field(default_factory=list)
    estimated_minutes: int = Field(default=20, ge=5, le=240)
    required_tools: list[str] = Field(default_factory=list)
    skipped_due_to_verified_mastery: bool = False
    needs_diagnostic_check: bool = False
    readiness_status: str = "CURRICULUM_READY"
    limitations: list[str] = Field(default_factory=list)


class CurriculumModuleSpec(BaseModel):
    """Ordered module grouping related lessons."""

    module_id: str
    title: str
    objective: str
    learning_phase: str = "foundations"
    lessons: list[LessonSpec] = Field(default_factory=list)


class PersonalizedCurriculumPlan(BaseModel):
    """Final Module 11 / 11.1 output contract consumed by Module 12."""

    curriculum_id: str = Field(default_factory=lambda: f"curr_{uuid.uuid4().hex[:10]}")
    curriculum_version: int = 1
    resource_collection_version: int = 1
    competency_graph_version: int = 1
    learner_path_version: int = 1
    goal_id: str
    learner_id: str
    target_skill: str
    selected_resource_ids: list[str] = Field(default_factory=list)
    acquired_resource_ids: list[str] = Field(default_factory=list)
    metadata_only_resource_ids: list[str] = Field(default_factory=list)
    ingested_artifact_ids: list[str] = Field(default_factory=list)
    knowledge_unit_ids: list[str] = Field(default_factory=list)
    resource_evaluations: list[ResourceEvaluationResult] = Field(default_factory=list)
    evidence_items: list[ClassifiedEvidenceItem] = Field(default_factory=list)
    competencies: list[DiscoveredCompetency] = Field(default_factory=list)
    ordered_competency_ids: list[str] = Field(default_factory=list)
    modules: list[CurriculumModuleSpec] = Field(default_factory=list)
    coverage_report: CurriculumCoverageReport
    missing_evidence_requirements: list[str] = Field(default_factory=list)
    supplementary_history: list[SupplementaryRoundRecord] = Field(default_factory=list)
    personalization_decisions: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    supplementary_rounds_run: int = 0
    readiness_status: str = "TEACHING_READY"
    resource_discovery_status: str = "DISCOVERY_COMPLETE"
    content_ingestion_status: str = "METADATA_ONLY"
    curriculum_planning_status: str = "CURRICULUM_READY"
    teaching_readiness_status: str = "METADATA_ONLY"
    verification_preparation_status: str = "NOT_STARTED"
    validation_errors: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
