"""Dynamic skill-agnostic perception pipeline generator from feature DAG and capabilities."""

from __future__ import annotations

from backend.app.modules.m08_skill_verification.enums import CriterionValidationStatus
from backend.app.modules.m09_skill_generalization.capabilities.capability_index import (
    CapabilityRegistry,
)
from backend.app.modules.m09_skill_generalization.enums import FailurePolicy
from backend.app.modules.m09_skill_generalization.schemas import (
    CapabilityGapReport,
    ComputeBudget,
    ExecutionEnvironment,
    FeatureDependencyGraph,
    FeatureRequirement,
    LearningObjectiveInput,
    OperationDependency,
    PerceptionOperation,
    PerceptionPipelinePlan,
)


def generate_perception_pipeline(
    objective: LearningObjectiveInput,
    requirements: list[FeatureRequirement],
    dep_graph: FeatureDependencyGraph,
    gap_report: CapabilityGapReport,
    registry: CapabilityRegistry,
    environment: ExecutionEnvironment,
    budget: ComputeBudget | None = None,
) -> PerceptionPipelinePlan:
    """
    Input:
        objective (LearningObjectiveInput): Source-grounded task objective.
        requirements (list[FeatureRequirement]): Discovered feature requirements.
        dep_graph (FeatureDependencyGraph): Validated topological feature DAG.
        gap_report (CapabilityGapReport): Capability resolution & missing gaps report.
        registry (CapabilityRegistry): Allowlisted capability index.
        environment (ExecutionEnvironment): Active sensor/compute environment.
        budget (ComputeBudget | None): Optional hard execution budget override.

    Processing:
        1. Iterate over `dep_graph.execution_order` in valid topological order.
        2. Resolve registered local tool IDs implementing each feature's required capabilities.
        3. Deduplicate repeated tool invocations while preserving typed `OperationDependency` edges.
        4. Bind each supported feature to its producing operation's `output_key`.

    Output:
        PerceptionPipelinePlan: Typed, validated, versioned perception execution plan.

    Edge Cases Considered:
        - Zero hardcoded skill-name branches.
        - Skips unobservable/unsupported features cleanly while recording their gaps.
    """
    req_by_id = {r.feature_id: r for r in requirements}
    active_budget = budget or ComputeBudget(
        max_latency_ms=environment.max_latency_ms,
        allow_cloud_calls=environment.allow_cloud_calls,
    )
    operations: list[PerceptionOperation] = []
    op_deps: list[OperationDependency] = []
    tool_to_op_id: dict[str, str] = {}
    output_bindings: dict[str, str] = {}
    calib_reqs: list[str] = []
    limitations: list[str] = []

    for fid in dep_graph.execution_order:
        req = req_by_id.get(fid)
        if req is None:
            continue
        calib_reqs.extend(req.calibration_requirements)
        limitations.extend(req.limitations)

        if fid not in gap_report.supported_features:
            continue

        prev_op_id: str | None = None
        for dep_fid in req.dependencies:
            # Chain upstream tool if already scheduled
            if dep_fid in output_bindings:
                upstream_key = output_bindings[dep_fid]
                for op in operations:
                    if op.output_key == upstream_key:
                        prev_op_id = op.operation_id
                        break

        for cap in req.required_capabilities:
            matches = registry.find_by_capability(cap, environment.available_modalities)
            if not matches:
                continue
            tool = matches[0]
            if tool.tool_id in tool_to_op_id:
                existing_op_id = tool_to_op_id[tool.tool_id]
                output_bindings[fid] = next(
                    op.output_key for op in operations if op.operation_id == existing_op_id
                )
                prev_op_id = existing_op_id
                continue

            op_id = f"op_{len(operations) + 1}_{tool.tool_id.replace('.', '_')}"
            out_key = f"out_{tool.tool_id.replace('.', '_')}"
            deps_list = [prev_op_id] if prev_op_id else []
            input_refs = [
                next(op.output_key for op in operations if op.operation_id == prev_op_id)
                if prev_op_id
                else "rgb_frame"
            ]
            operations.append(
                PerceptionOperation(
                    operation_id=op_id,
                    tool_id=tool.tool_id,
                    tool_version=tool.version,
                    input_refs=input_refs,
                    output_key=out_key,
                    coordinate_space=tool.coordinate_space,
                    dependencies=deps_list,
                    timeout_ms=min(500.0, active_budget.max_latency_ms),
                    failure_policy=(
                        FailurePolicy.ABORT_INSUFFICIENT_EVIDENCE
                        if req.critical
                        else FailurePolicy.MARK_OPTIONAL_MISSING
                    ),
                )
            )
            if prev_op_id:
                op_deps.append(
                    OperationDependency(
                        source_operation_id=prev_op_id,
                        target_operation_id=op_id,
                        data_key=input_refs[0],
                    )
                )
            tool_to_op_id[tool.tool_id] = op_id
            output_bindings[fid] = out_key
            prev_op_id = op_id

    return PerceptionPipelinePlan(
        learner_id=objective.learner_id,
        task_id=objective.task_id,
        step_id=objective.step_id,
        expected_state_id=objective.expected_state_id or f"exp_{objective.task_id}",
        required_features=requirements,
        operations=operations,
        dependencies=op_deps,
        output_feature_bindings=output_bindings,
        required_modalities=list(objective.available_modalities) or ["rgb_camera"],
        calibration_requirements=sorted(set(calib_reqs)),
        execution_budget=active_budget,
        capability_gaps=list(gap_report.gaps),
        source_evidence_ids=list(objective.source_evidence_ids),
        validation_status=CriterionValidationStatus.PROVISIONAL,
        limitations=sorted(set(limitations)),
    )
