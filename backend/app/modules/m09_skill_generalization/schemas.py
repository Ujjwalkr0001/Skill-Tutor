"""Typed Pydantic schemas for Module 09 feature discovery, planning, and execution."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m08_skill_verification.enums import CriterionValidationStatus
from backend.app.modules.m08_skill_verification.schemas import VerificationPlan
from backend.app.modules.m09_skill_generalization.enums import (
    CapabilityStatus,
    ExecutionMode,
    FailurePolicy,
    GapReason,
)


class LearningObjectiveInput(BaseModel):
    """Source-grounded objective describing an unfamiliar or existing skill step."""

    learner_id: str = "default_learner"
    skill_id: str
    task_id: str
    step_id: str = "S1"
    expected_state_id: str = ""
    objective_text: str
    success_criteria: list[str] = Field(default_factory=list)
    available_modalities: list[str] = Field(default_factory=lambda: ["rgb_camera"])
    source_evidence_ids: list[str] = Field(default_factory=list)
    expected_values: dict[str, Any] = Field(default_factory=dict)
    has_reference_calibration: bool = False
    is_safety_critical: bool = False


class FeatureRequirement(BaseModel):
    """Single observable physical or structural feature required for verification."""

    feature_id: str
    semantic_name: str
    feature_type: str
    target_entity: str | None = None
    description: str
    expected_value_reference: str | None = None
    measurement_unit: str | None = None
    coordinate_space: str = "normalized_0_1"
    required_modalities: list[str] = Field(default_factory=lambda: ["rgb_camera"])
    required_capabilities: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    critical: bool = False
    observable: bool | None = None
    calibration_requirements: list[str] = Field(default_factory=list)
    quality_requirements: list[str] = Field(default_factory=lambda: ["sharp_enough", "lit_enough"])
    source_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class FeatureDependencyNode(BaseModel):
    """Typed node in the feature requirement DAG."""

    node_id: str
    feature_id: str
    input_type: str
    output_type: str
    semantic_feature_type: str
    coordinate_space: str = "normalized_0_1"
    unit: str | None = None
    dependencies: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    estimated_cost_ms: float = Field(default=5.0, ge=0.0)


class FeatureDependencyGraph(BaseModel):
    """Validated directed acyclic graph of feature extraction dependencies."""

    nodes: list[FeatureDependencyNode] = Field(default_factory=list)
    execution_order: list[str] = Field(default_factory=list)
    is_valid: bool = True
    validation_errors: list[str] = Field(default_factory=list)


class CapabilityMetadata(BaseModel):
    """Searchable capability descriptor extending the Module 08 tool registry."""

    tool_id: str
    version: str = "1.0.0"
    capabilities: list[str] = Field(default_factory=list)
    supported_feature_types: list[str] = Field(default_factory=list)
    input_types: list[str] = Field(default_factory=list)
    output_types: list[str] = Field(default_factory=list)
    coordinate_space: str = "image_pixels"
    supports_localization: bool = False
    requires_calibration: bool = False
    required_modalities: list[str] = Field(default_factory=lambda: ["rgb_camera"])
    execution_environment: str = "local_cpu"
    estimated_latency_ms: float = Field(default=10.0, ge=0.0)
    estimated_memory_mb: float = Field(default=16.0, ge=0.0)
    api_cost_usd: float = Field(default=0.0, ge=0.0)
    validation_status: CriterionValidationStatus = CriterionValidationStatus.PROVISIONAL
    limitations: list[str] = Field(default_factory=list)


class ExecutionEnvironment(BaseModel):
    """Describes currently available sensors, compute, and calibration."""

    available_modalities: list[str] = Field(default_factory=lambda: ["rgb_camera"])
    execution_environment: str = "local_cpu"
    has_reference_calibration: bool = False
    max_latency_ms: float = Field(default=2000.0, gt=0.0)
    allow_cloud_calls: bool = False


class CapabilityGap(BaseModel):
    """Structured explanation of a missing, unobservable, or uncalibrated capability."""

    feature_id: str
    semantic_name: str
    status: CapabilityStatus
    reason: GapReason
    missing_capability: str
    detail: str


class CapabilityGapReport(BaseModel):
    """Aggregate report separating directly supported, composed, and unsupported features."""

    supported_features: list[str] = Field(default_factory=list)
    composed_features: dict[str, list[str]] = Field(default_factory=dict)
    feature_statuses: dict[str, CapabilityStatus] = Field(default_factory=dict)
    gaps: list[CapabilityGap] = Field(default_factory=list)
    all_critical_supported: bool = True


class CapabilityExpansionProposal(BaseModel):
    """Offline proposal for closing a detected capability gap (never auto-installed)."""

    proposal_id: str = Field(default_factory=lambda: f"prop_{uuid.uuid4().hex[:10]}")
    missing_capability: str
    required_feature: str
    candidate_approaches: list[str] = Field(default_factory=list)
    hardware_requirement: str = "local_cpu"
    requires_additional_data: bool = True
    requires_domain_validation: bool = True
    deployment_status: str = "NOT_APPROVED"
    limitations: list[str] = Field(default_factory=list)


class ComputeBudget(BaseModel):
    """Hard safety envelope bounding pipeline execution."""

    max_operations: int = Field(default=16, ge=1, le=64)
    max_latency_ms: float = Field(default=2000.0, gt=0.0)
    max_image_side: int = Field(default=1280, ge=128, le=4096)
    allow_cloud_calls: bool = False


class PerceptionOperation(BaseModel):
    """Single validated tool invocation node inside a generated perception pipeline."""

    operation_id: str
    tool_id: str
    tool_version: str = "1.0.0"
    input_refs: list[str] = Field(default_factory=list)
    output_key: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    coordinate_space: str = "image_pixels"
    dependencies: list[str] = Field(default_factory=list)
    timeout_ms: float = Field(default=500.0, gt=0.0)
    failure_policy: FailurePolicy = FailurePolicy.ABORT_INSUFFICIENT_EVIDENCE


class OperationDependency(BaseModel):
    """Directed edge linking an upstream operation output to a downstream operation."""

    source_operation_id: str
    target_operation_id: str
    data_key: str


class PerceptionPipelinePlan(BaseModel):
    """Versioned, validated, skill-agnostic perception pipeline plan."""

    pipeline_id: str = Field(default_factory=lambda: f"pipe_{uuid.uuid4().hex[:10]}")
    version: int = 1
    learner_id: str = "default_learner"
    task_id: str
    step_id: str
    expected_state_id: str
    required_features: list[FeatureRequirement] = Field(default_factory=list)
    operations: list[PerceptionOperation] = Field(default_factory=list)
    dependencies: list[OperationDependency] = Field(default_factory=list)
    output_feature_bindings: dict[str, str] = Field(default_factory=dict)
    required_modalities: list[str] = Field(default_factory=lambda: ["rgb_camera"])
    coordinate_transform_requirements: list[str] = Field(default_factory=list)
    calibration_requirements: list[str] = Field(default_factory=list)
    execution_budget: ComputeBudget = Field(default_factory=ComputeBudget)
    capability_gaps: list[CapabilityGap] = Field(default_factory=list)
    source_evidence_ids: list[str] = Field(default_factory=list)
    validation_status: CriterionValidationStatus = CriterionValidationStatus.PROVISIONAL
    limitations: list[str] = Field(default_factory=list)


class GeneralizedPlanBundle(BaseModel):
    """Cached combination of perception pipeline, M08 verification plan, and gap report."""

    bundle_id: str = Field(default_factory=lambda: f"gen_{uuid.uuid4().hex[:10]}")
    version: int = 1
    skill_id: str
    task_id: str
    step_id: str
    expected_state_version: int = 1
    source_evidence_version: int = 1
    tool_registry_version: str = "1.0.0"
    execution_mode: ExecutionMode = ExecutionMode.EXPERIMENTAL_GENERALIZED
    dependency_graph: FeatureDependencyGraph
    gap_report: CapabilityGapReport
    expansion_proposals: list[CapabilityExpansionProposal] = Field(default_factory=list)
    perception_plan: PerceptionPipelinePlan
    verification_plan: VerificationPlan
    is_executable: bool = True
    validation_errors: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
