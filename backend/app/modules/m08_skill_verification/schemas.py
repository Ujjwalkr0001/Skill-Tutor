"""Typed schemas for Module 08 AMVE tool specs, declarative loss DSL, plans, and results."""

from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

from backend.app.modules.m08_skill_verification.enums import (
    CriterionValidationStatus,
    GeometryType,
    LocalizationStatus,
    SkillVerdict,
    VerificationCategory,
)


class VerificationToolSpecification(BaseModel):
    """Versioned contract describing one allowlisted perception or math tool."""

    tool_id: str
    version: str = "1.0.0"
    description: str
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    supported_feature_types: list[str] = Field(default_factory=list)
    supported_units: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    calibration_requirements: list[str] = Field(default_factory=list)
    expected_compute_cost: str = "LOW"
    supports_localization: bool = False
    limitations: list[str] = Field(default_factory=list)


class LossComponentSpecification(BaseModel):
    """Declarative, eval-free loss component bound to typed expected/observed references."""

    loss_id: str
    operation: str
    expected_key: str
    observed_key: str
    normalizer: float = Field(default=1.0, gt=0.0)
    weight: float = Field(default=1.0, ge=0.0)
    acceptable_max_loss: float = Field(default=0.25, ge=0.0, le=1.0)
    critical: bool = False
    optional: bool = False
    input_unit: str = "dimensionless"
    output_unit: str = "normalized_0_1"
    geometry_key: str | None = None
    correction_objective: str = ""
    validation_status: CriterionValidationStatus = CriterionValidationStatus.PROVISIONAL


class ConstraintSpecification(BaseModel):
    """Hard boolean or range constraint evaluated separately from weighted average loss."""

    constraint_id: str
    observed_key: str
    operator: str  # "eq" | "ne" | "gte" | "lte" | "between" | "is_true"
    expected_value: Any
    max_value: Any | None = None
    critical: bool = True
    error_message: str = ""
    geometry_key: str | None = None


class VerificationPlan(BaseModel):
    """Versioned, cacheable verification plan reused across practical learner attempts."""

    plan_id: str = Field(default_factory=lambda: f"vpl_{uuid.uuid4().hex[:10]}")
    version: int = 1
    skill_id: str
    task_id: str
    step_id: str
    expected_state_id: str = ""
    verification_categories: list[VerificationCategory] = Field(default_factory=list)
    required_features: list[str] = Field(default_factory=list)
    optional_features: list[str] = Field(default_factory=list)
    selected_tools: list[str] = Field(default_factory=list)
    loss_components: list[LossComponentSpecification] = Field(default_factory=list)
    critical_constraints: list[ConstraintSpecification] = Field(default_factory=list)
    acceptable_composite_loss: float = Field(default=0.25, ge=0.0, le=1.0)
    min_evidence_coverage: float = Field(default=0.8, ge=0.0, le=1.0)
    renormalize_optional_weights: bool = True
    validation_status: CriterionValidationStatus = CriterionValidationStatus.PROVISIONAL
    source_evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ComponentLossResult(BaseModel):
    """Calculated result for one individual normalized loss component."""

    loss_id: str
    operation: str
    expected_value: Any = None
    observed_value: Any = None
    normalized_loss: float | None = None
    weight: float = 0.0
    critical: bool = False
    passed: bool | None = None
    available: bool = False
    limitations: list[str] = Field(default_factory=list)


class ConstraintResult(BaseModel):
    """Evaluation result for an individual hard critical constraint."""

    constraint_id: str
    observed_key: str
    observed_value: Any = None
    expected_value: Any = None
    critical: bool = True
    available: bool = False
    passed: bool | None = None
    error_message: str = ""


class LocalizedSkillError(BaseModel):
    """Component-level spatial or structural mistake grounded in actual observed geometry."""

    error_id: str = Field(default_factory=lambda: f"err_{uuid.uuid4().hex[:8]}")
    component_loss_id: str
    feature_id: str
    error_type: str
    expected_value: Any = None
    observed_value: Any = None
    deviation: float | None = None
    normalized_loss: float | None = None
    observed_geometry: dict[str, Any] | None = None
    expected_geometry: dict[str, Any] | None = None
    geometry_type: GeometryType = GeometryType.BOUNDING_BOX
    coordinate_space: str = "NORMALIZED_0_1"
    source_frame_id: str = ""
    source_generation: int = 1
    severity: str = "MODERATE"
    correction_objective: str = ""
    localization_status: LocalizationStatus = LocalizationStatus.UNLOCALIZED
    limitations: list[str] = Field(default_factory=list)


class SkillVerificationResult(BaseModel):
    """Complete objective-aware verification output emitted by the AMVE executor."""

    verification_id: str = Field(default_factory=lambda: f"ver_{uuid.uuid4().hex[:10]}")
    plan_id: str
    plan_version: int
    session_id: str
    task_id: str
    step_id: str
    expected_state_id: str = ""
    observed_state_id: str = ""
    verdict: SkillVerdict
    composite_loss: float | None = None
    component_losses: list[ComponentLossResult] = Field(default_factory=list)
    critical_constraint_results: list[ConstraintResult] = Field(default_factory=list)
    evidence_coverage: float = 0.0
    missing_required_features: list[str] = Field(default_factory=list)
    localized_errors: list[LocalizedSkillError] = Field(default_factory=list)
    corrective_annotations: list[dict[str, Any]] = Field(default_factory=list)
    spoken_feedback: str = ""
    frame_ids: list[str] = Field(default_factory=list)
    verification_latency_ms: float = 0.0
    verified_at: float = Field(default_factory=time.time)
    limitations: list[str] = Field(default_factory=list)
