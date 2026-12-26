"""Pydantic v2 contracts and MasteryEvidenceProvider protocol for Module 07."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    LearningModality,
    SkillLevel,
    SpeakingPace,
)
from backend.app.modules.m07_curriculum.enums import (
    AssistanceLevel,
    CompetencyCategory,
    CoverageLevel,
    CurriculumStatus,
    DifficultyLevel,
    LessonType,
    MasteryState,
    PaceAction,
    RevisionReason,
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


class MasteryEvidenceRecord(BaseModel):
    """Single concept or step mastery snapshot supplied by future Module 16."""

    target_node_id: str
    mastery_state: MasteryState = MasteryState.UNKNOWN
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    attempt_count: int = Field(default=0, ge=0)
    repeated_mistakes: int = Field(default=0, ge=0)


@runtime_checkable
class MasteryEvidenceProvider(Protocol):
    """Protocol decoupling Module 07 from future Module 16 Personal Knowledge Graph."""

    async def get_mastery_states(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        node_ids: list[str],
    ) -> dict[str, MasteryEvidenceRecord]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier.
            node_ids (list[str]):
                Graph node identifiers whose verified mastery is requested.

        Processing:
            1. Look up verified mastery evidence for the requested nodes.

        Output:
            dict[str, MasteryEvidenceRecord]:
                Mapping from node ID to verified mastery state.

        Edge Cases Considered:
            - Returns `UNKNOWN` rather than assuming mastery during cold start.
        """
        ...


class ColdStartMasteryProvider:
    """Default cold-start provider returning UNKNOWN until Module 16 is active."""

    async def get_mastery_states(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        node_ids: list[str],
    ) -> dict[str, MasteryEvidenceRecord]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier.
            node_ids (list[str]):
                Graph node identifiers queried.

        Processing:
            1. Return a `MasteryEvidenceRecord` with `mastery_state=UNKNOWN` for each node.

        Output:
            dict[str, MasteryEvidenceRecord]:
                Cold-start mastery mapping with zero fabricated scores.

        Edge Cases Considered:
            - Never treats self-reported skill level as verified mastery.
        """
        _ = (learner_id, goal_id)
        return {
            nid: MasteryEvidenceRecord(target_node_id=nid, mastery_state=MasteryState.UNKNOWN)
            for nid in node_ids
        }


class Competency(BaseModel):
    """Structured skill competency extracted from source-grounded graph nodes."""

    competency_id: str
    name: str
    description: str = ""
    category: CompetencyCategory = CompetencyCategory.PROCEDURAL
    source_node_ids: list[str] = Field(default_factory=list)
    prerequisite_competency_ids: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    priority_score: float = 0.0
    coverage_level: CoverageLevel = CoverageLevel.SUFFICIENT
    mastery_state: MasteryState = MasteryState.UNKNOWN


class CoverageReport(BaseModel):
    """Curriculum coverage report identifying source-grounded gaps."""

    curriculum_id: str | None = None
    goal_id: uuid.UUID
    total_competencies: int
    sufficient_count: int
    partial_count: int
    insufficient_count: int
    overall_coverage: CoverageLevel
    missing_prerequisite_node_ids: list[str] = Field(default_factory=list)
    missing_expected_state_step_ids: list[str] = Field(default_factory=list)
    unverified_gaps: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class LearnerCurriculumContext(BaseModel):
    """Structured learner context consumed by Module 07 planning and adaptation."""

    learner_id: uuid.UUID
    goal_id: uuid.UUID
    skill_name: str
    learning_objective: str
    preferred_language: str = "hi-IN"
    secondary_languages: list[str] = Field(default_factory=list)
    self_reported_skill_level: SkillLevel = SkillLevel.UNKNOWN
    desired_skill_level: SkillLevel = SkillLevel.INTERMEDIATE
    is_mastery_verified: bool = False
    speaking_pace: SpeakingPace = SpeakingPace.NORMAL
    explanation_detail: ExplanationDetail = ExplanationDetail.STANDARD
    preferred_learning_modality: LearningModality = LearningModality.MIXED
    daily_available_minutes: int = 30
    learning_days_per_week: int = 5
    connectivity_preference: ConnectivityPreference = ConnectivityPreference.STANDARD
    mastery_by_node_id: dict[str, MasteryEvidenceRecord] = Field(default_factory=dict)


class PracticalStepReference(BaseModel):
    """Cross-modal reference tying a practical task step to Module 6 verification contracts."""

    step_id: str
    step_order: int
    step_name: str
    action_description: str = ""
    expected_state_id: str | None = None
    action_specification_id: str | None = None
    success_criterion_ids: list[str] = Field(default_factory=list)
    common_mistake_ids: list[str] = Field(default_factory=list)
    reference_evidence_ids: list[str] = Field(default_factory=list)
    verification_available: bool = False
    limitations: list[str] = Field(default_factory=list)


class PracticalTask(BaseModel):
    """Hands-on practical task referencing grounded Module 6 steps and expected states."""

    task_id: str
    lesson_id: str
    title: str
    objective: str
    difficulty: DifficultyLevel = DifficultyLevel.BEGINNER
    assistance_level: AssistanceLevel = AssistanceLevel.STEP_BY_STEP_GUIDANCE
    estimated_minutes: int = Field(default=10, ge=1, le=180)
    steps: list[PracticalStepReference] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)


class MasteryCheckpoint(BaseModel):
    """Independent assessment checkpoint marking module mastery readiness."""

    checkpoint_id: str
    module_id: str
    title: str
    target_step_ids: list[str] = Field(default_factory=list)
    required_success_criterion_ids: list[str] = Field(default_factory=list)
    is_independent: bool = True
    notes: str = "Verified mastery updates occur in future Module 16/18 assessments."


class Lesson(BaseModel):
    """Individual instructional unit inside a LearningModule."""

    lesson_id: str
    module_id: str
    sequence_order: int
    title: str
    objective: str
    lesson_type: LessonType = LessonType.GUIDED_PRACTICE
    difficulty: DifficultyLevel = DifficultyLevel.BEGINNER
    assistance_level: AssistanceLevel = AssistanceLevel.STEP_BY_STEP_GUIDANCE
    estimated_minutes: int = Field(default=15, ge=1, le=180)
    target_competency_ids: list[str] = Field(default_factory=list)
    prerequisite_lesson_ids: list[str] = Field(default_factory=list)
    tasks: list[PracticalTask] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class LearningModule(BaseModel):
    """Cohesive group of sequenced lessons covering related competencies."""

    module_id: str
    curriculum_id: str
    sequence_order: int
    title: str
    description: str = ""
    difficulty: DifficultyLevel = DifficultyLevel.BEGINNER
    estimated_minutes: int = Field(default=30, ge=1)
    competency_ids: list[str] = Field(default_factory=list)
    prerequisite_module_ids: list[str] = Field(default_factory=list)
    lessons: list[Lesson] = Field(default_factory=list)
    checkpoint: MasteryCheckpoint | None = None


class Curriculum(BaseModel):
    """Versioned, source-grounded personalized curriculum aggregate."""

    curriculum_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    title: str
    skill_name: str
    version: int = 1
    status: CurriculumStatus = CurriculumStatus.ACTIVE
    source_graph_version: int = 1
    preferred_language: str = "hi-IN"
    total_estimated_minutes: int = 0
    competencies: list[Competency] = Field(default_factory=list)
    modules: list[LearningModule] = Field(default_factory=list)
    coverage_report: CoverageReport
    limitations: list[str] = Field(default_factory=list)
    processing_version: str = "m07-v1.0.0"
    created_at: datetime = Field(default_factory=_utc_now)


class LearningPaceContext(BaseModel):
    """Observed learner pacing signals driving adaptive pace decisions."""

    learner_id: uuid.UUID
    goal_id: uuid.UUID
    current_speaking_pace: SpeakingPace = SpeakingPace.NORMAL
    current_assistance_level: AssistanceLevel = AssistanceLevel.STEP_BY_STEP_GUIDANCE
    expected_duration_minutes: float = Field(default=15.0, gt=0.0)
    actual_duration_minutes: float = Field(default=15.0, gt=0.0)
    mistake_count: int = Field(default=0, ge=0)
    mastery_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    requested_slower: bool = False
    requested_faster: bool = False
    connectivity_preference: ConnectivityPreference = ConnectivityPreference.STANDARD


class PaceDecision(BaseModel):
    """Explicit, explainable adaptive pacing recommendation."""

    action: PaceAction
    recommended_speaking_pace: SpeakingPace
    recommended_assistance_level: AssistanceLevel
    recommended_lesson_minutes: int
    insert_remediation: bool = False
    rationale: list[str] = Field(default_factory=list)


class RemediationPlan(BaseModel):
    """Targeted remedial steps triggered when a learner struggles repeatedly."""

    remediation_id: str
    goal_id: uuid.UUID
    target_step_id: str | None = None
    missing_prerequisite_node_ids: list[str] = Field(default_factory=list)
    recommended_review_lesson_ids: list[str] = Field(default_factory=list)
    assistance_level: AssistanceLevel = AssistanceLevel.DEMONSTRATION
    rationale: str


class CurriculumChangeSet(BaseModel):
    """Durable record of an incremental curriculum revision."""

    curriculum_change_set_id: str
    curriculum_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    previous_version: int
    new_version: int
    reason: RevisionReason
    source_graph_version: int
    added_module_ids: list[str] = Field(default_factory=list)
    updated_module_ids: list[str] = Field(default_factory=list)
    invalidated_module_ids: list[str] = Field(default_factory=list)
    affected_lesson_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utc_now)


class LessonContextBundle(BaseModel):
    """Bounded teaching context assembled for future Module 10/15 AI teachers."""

    lesson_id: str
    module_id: str
    curriculum_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    lesson_title: str
    lesson_objective: str
    preferred_language: str
    speaking_pace: SpeakingPace
    explanation_detail: ExplanationDetail
    assistance_level: AssistanceLevel
    connectivity_preference: ConnectivityPreference
    tasks: list[PracticalTask] = Field(default_factory=list)
    prerequisite_lesson_ids: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class CurriculumValidationReport(BaseModel):
    """Validation findings confirming structural and provenance integrity."""

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CurriculumGenerateRequest(BaseModel):
    """Request body for generating a curriculum from a goal's procedural graph."""

    graph_version: int = Field(default=1, ge=1)
    include_optional_reviews: bool = True


class LearningPathReviseRequest(BaseModel):
    """Request body triggering incremental revision after graph or preference changes."""

    reason: RevisionReason = RevisionReason.GRAPH_CHANGED
    added_node_ids: list[str] = Field(default_factory=list)
    updated_node_ids: list[str] = Field(default_factory=list)
    invalidated_node_ids: list[str] = Field(default_factory=list)
    new_graph_version: int = Field(default=2, ge=1)


class LearningPaceUpdateRequest(BaseModel):
    """Request body reporting learner pace preferences or recent session signals."""

    speaking_pace: SpeakingPace | None = None
    explanation_detail: ExplanationDetail | None = None
    daily_available_minutes: int | None = Field(default=None, ge=5, le=480)
    expected_duration_minutes: float | None = Field(default=None, gt=0.0)
    actual_duration_minutes: float | None = Field(default=None, gt=0.0)
    mistake_count: int = Field(default=0, ge=0)
    mastery_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    requested_slower: bool = False
    requested_faster: bool = False
