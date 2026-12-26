"""ExpectedState, ActionSpecification, and SuccessCriterion builders."""

from __future__ import annotations

import uuid

from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit
from backend.app.modules.m06_graph.enums import (
    GraphValidationStatus,
    StatePhase,
    ToleranceStatus,
)
from backend.app.modules.m06_graph.schemas import (
    ActionSpecification,
    ExpectedCondition,
    ExpectedState,
    SuccessCriterion,
)


def build_expected_state_and_action_spec(
    unit: MultimodalKnowledgeUnit,
    step_id: str,
    procedure_id: str,
    graph_version: int = 1,
) -> tuple[ExpectedState, ActionSpecification, list[SuccessCriterion]]:
    """
    Input:
        unit (MultimodalKnowledgeUnit):
            Source Module 5 knowledge unit describing a practical step.
        step_id (str):
            Canonical PracticalStep node ID.
        procedure_id (str):
            Parent Procedure node ID.
        graph_version (int):
            Graph version tag attached to generated contracts.

    Processing:
        1. Determine observable requirements strictly from available modalities
           and `VerificationEvidenceMetadata` (never fabricating screenshots or tolerances).
        2. Construct a qualitative `SuccessCriterion` with `tolerance_status=NOT_APPLICABLE`
           or `REQUIRES_VALIDATION` when quantitative thresholds are absent.
        3. Build `ExpectedState` (`POST_ACTION`) and `ActionSpecification`.

    Output:
        tuple[ExpectedState, ActionSpecification, list[SuccessCriterion]]:
            Generated expected state, action specification, and success criteria.

    Edge Cases Considered:
        - Never invents numerical acceptance thresholds.
        - Preserves unobservable/missing visual evidence limitations explicitly.
    """
    vmeta = unit.verification_evidence_metadata
    limitations = list(vmeta.evidence_limitations)
    unobservable: list[str] = []

    obs_types: list[str] = []
    if vmeta.available_procedural_evidence:
        obs_types.append("PROCEDURAL_ACTION")
    if vmeta.available_functional_evidence:
        obs_types.extend(["FORMULA_OR_CODE", "OUTPUT_VALUE"])
    if unit.reference_frame_ids:
        obs_types.append("VISUAL_FRAME")
    else:
        unobservable.append("No reference visual screenshot/frame available.")
        limitations.append("No reference visual evidence linked; text-only grounding.")

    criterion = SuccessCriterion(
        criterion_id=f"crit_{uuid.uuid4().hex[:12]}",
        step_id=step_id,
        criterion_description=f"Learner completes step: {unit.title}",
        criterion_type="FUNCTIONAL" if vmeta.available_functional_evidence else "PROCEDURAL",
        tolerance_status=(
            ToleranceStatus.REQUIRES_VALIDATION
            if vmeta.available_reference_measurements
            else ToleranceStatus.NOT_APPLICABLE
        ),
        criticality="REQUIRED",
        source_evidence_ids=[unit.knowledge_unit_id, *unit.source_artifact_ids],
        validation_status=GraphValidationStatus.SOURCE_SUPPORTED,
        limitations=list(limitations),
    )

    conditions = [
        ExpectedCondition(
            attribute="step_completed",
            operator="EQUALS",
            expected_value=True,
            source_evidence_ids=[unit.knowledge_unit_id],
        )
    ]

    expected_state = ExpectedState(
        expected_state_id=f"es_{uuid.uuid4().hex[:12]}",
        step_id=step_id,
        state_name=f"Completed: {unit.title}",
        state_phase=StatePhase.POST_ACTION,
        learning_objective=unit.title,
        required_conditions=conditions,
        expected_visual_features=list(vmeta.available_feature_types),
        expected_functional_outcomes=list(unit.candidate_outcomes),
        required_observation_types=obs_types or ["APPLICATION_CONTEXT"],
        unobservable_properties=unobservable,
        success_criterion_ids=[criterion.criterion_id],
        reference_evidence_ids=[unit.knowledge_unit_id, *unit.reference_frame_ids],
        limitations=limitations,
        validation_status=GraphValidationStatus.SOURCE_SUPPORTED,
        graph_version=graph_version,
    )

    action_spec = ActionSpecification(
        action_specification_id=f"act_{uuid.uuid4().hex[:12]}",
        step_id=step_id,
        procedure_id=procedure_id,
        learning_objective=unit.title,
        action_description=unit.normalized_text,
        preconditions=list(unit.candidate_preconditions),
        expected_postconditions=list(unit.candidate_outcomes),
        observable_outcome_features=obs_types,
        reference_evidence_ids=[unit.knowledge_unit_id, *unit.source_artifact_ids],
        limitations=limitations,
        validation_status=GraphValidationStatus.SOURCE_SUPPORTED,
        graph_version=graph_version,
    )
    return expected_state, action_spec, [criterion]
