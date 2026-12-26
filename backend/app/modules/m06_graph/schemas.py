"""Pydantic v2 contracts for Module 6 graphs, ExpectedState, ActionSpecification, and changes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, Field

from backend.app.modules.m06_graph.enums import (
    CoreNodeType,
    CoreRelationshipType,
    GraphValidationStatus,
    PrerequisiteType,
    StatePhase,
    ToleranceStatus,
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
        - Uses timezone-aware UTC instead of deprecated naive datetime.
    """
    return datetime.now(UTC)


class ContextProfile(BaseModel):
    """Bounded domain context assembled prior to entity and relationship extraction."""

    context_profile_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    target_skill: str
    domain: str
    subdomains: list[str] = Field(default_factory=list)
    learning_objective: str
    resource_languages: list[str] = Field(default_factory=list)
    technical_vocabulary: list[str] = Field(default_factory=list)
    available_modalities: list[str] = Field(default_factory=list)
    known_schema_types: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    profile_version: int = 1


class SchemaExtension(BaseModel):
    """Validated domain-specific subtype attached to a stable core ontology node type."""

    name: str
    description: str
    parent_core_type: CoreNodeType
    allowed_attributes: list[str] = Field(default_factory=list)
    allowed_relationships: list[CoreRelationshipType] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.INFERRED_CANDIDATE


class GraphNode(BaseModel):
    """Canonical node stored inside the procedural knowledge graph."""

    node_id: str
    node_type: CoreNodeType
    semantic_type: str | None = None
    name: str
    description: str = ""
    aliases: list[str] = Field(default_factory=list)
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    source_evidence_ids: list[str] = Field(default_factory=list)
    properties: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED
    graph_version: int = 1


class GraphEdge(BaseModel):
    """Directed, source-grounded relationship between two canonical graph nodes."""

    relationship_id: str
    source_node_id: str
    target_node_id: str
    relationship_type: CoreRelationshipType
    semantic_description: str = ""
    prerequisite_type: PrerequisiteType | None = None
    source_evidence_ids: list[str] = Field(default_factory=list)
    extraction_method: str = "deterministic"
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    limitations: list[str] = Field(default_factory=list)
    graph_version: int = 1


class ExpectedCondition(BaseModel):
    """Single verifiable condition attached to an ExpectedState."""

    attribute: str
    operator: str
    expected_value: str | int | float | bool
    source_evidence_ids: list[str] = Field(default_factory=list)


class SuccessCriterion(BaseModel):
    """Source-grounded success criterion without fabricated numerical thresholds."""

    criterion_id: str
    step_id: str
    criterion_description: str
    criterion_type: str
    expected_property: str | None = None
    expected_value: str | float | bool | None = None
    comparison_operator: str | None = None
    measurement_unit: str | None = None
    source_stated_tolerance: float | None = None
    tolerance_status: ToleranceStatus = ToleranceStatus.NOT_APPLICABLE
    criticality: str = "REQUIRED"
    source_evidence_ids: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED
    limitations: list[str] = Field(default_factory=list)


class ExpectedState(BaseModel):
    """Modality-independent expected state contract consumed by Modules 8, 9, and 14."""

    expected_state_id: str
    step_id: str
    state_name: str
    state_phase: StatePhase = StatePhase.POST_ACTION
    learning_objective: str
    required_conditions: list[ExpectedCondition] = Field(default_factory=list)
    optional_conditions: list[ExpectedCondition] = Field(default_factory=list)
    alternative_condition_groups: list[list[ExpectedCondition]] = Field(default_factory=list)
    forbidden_conditions: list[ExpectedCondition] = Field(default_factory=list)
    expected_visual_features: list[str] = Field(default_factory=list)
    expected_functional_outcomes: list[str] = Field(default_factory=list)
    required_observation_types: list[str] = Field(default_factory=list)
    unobservable_properties: list[str] = Field(default_factory=list)
    success_criterion_ids: list[str] = Field(default_factory=list)
    reference_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED
    graph_version: int = 1


class ActionSpecification(BaseModel):
    """Structured practical action specification linked to a PracticalStep."""

    action_specification_id: str
    step_id: str
    procedure_id: str
    learning_objective: str
    action_description: str
    preconditions: list[str] = Field(default_factory=list)
    expected_postconditions: list[str] = Field(default_factory=list)
    observable_outcome_features: list[str] = Field(default_factory=list)
    alternative_actions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    reference_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED
    graph_version: int = 1


class CommonMistake(BaseModel):
    """First-class mistake node linked to steps and corrections."""

    mistake_id: str
    name: str
    description: str
    related_step_ids: list[str] = Field(default_factory=list)
    correction_ids: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED


class Correction(BaseModel):
    """Remedial correction linked to a CommonMistake."""

    correction_id: str
    description: str
    related_mistake_ids: list[str] = Field(default_factory=list)
    remedial_knowledge_unit_ids: list[str] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    validation_status: GraphValidationStatus = GraphValidationStatus.SOURCE_SUPPORTED


class GraphChangeSet(BaseModel):
    """Durable graph mutation event consumed by future Modules 7, 8, 9, and 16."""

    graph_change_set_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    graph_version: int
    added_node_ids: list[str] = Field(default_factory=list)
    updated_node_ids: list[str] = Field(default_factory=list)
    invalidated_node_ids: list[str] = Field(default_factory=list)
    added_relationship_ids: list[str] = Field(default_factory=list)
    affected_procedure_ids: list[str] = Field(default_factory=list)
    affected_step_ids: list[str] = Field(default_factory=list)
    affected_expected_state_ids: list[str] = Field(default_factory=list)
    prerequisite_cycles: list[list[str]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=_utc_now)
    processing_version: str = "m06-v1.0.0"


class ProceduralGraphSnapshot(BaseModel):
    """Complete validated snapshot returned by the Module 6 graph builder."""

    learner_id: uuid.UUID
    goal_id: uuid.UUID
    graph_version: int
    context_profile: ContextProfile
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    expected_states: list[ExpectedState] = Field(default_factory=list)
    action_specifications: list[ActionSpecification] = Field(default_factory=list)
    success_criteria: list[SuccessCriterion] = Field(default_factory=list)
    common_mistakes: list[CommonMistake] = Field(default_factory=list)
    corrections: list[Correction] = Field(default_factory=list)
    prerequisite_cycles: list[list[str]] = Field(default_factory=list)
    validation_warnings: list[str] = Field(default_factory=list)
    change_set: GraphChangeSet
