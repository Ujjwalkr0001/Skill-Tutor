"""Safety and compatibility validator for dynamically generated perception plans."""

from __future__ import annotations

from backend.app.modules.m08_skill_verification.loss_dsl import validate_verification_plan
from backend.app.modules.m08_skill_verification.schemas import VerificationPlan
from backend.app.modules.m08_skill_verification.tool_registry import VerificationToolRegistry
from backend.app.modules.m09_skill_generalization.capabilities.capability_index import (
    CapabilityRegistry,
)
from backend.app.modules.m09_skill_generalization.schemas import (
    CapabilityGapReport,
    FeatureDependencyGraph,
    PerceptionPipelinePlan,
)


def validate_generalized_bundle(
    dep_graph: FeatureDependencyGraph,
    gap_report: CapabilityGapReport,
    perception_plan: PerceptionPipelinePlan,
    verification_plan: VerificationPlan,
    cap_registry: CapabilityRegistry,
    math_registry: VerificationToolRegistry,
) -> list[str]:
    """
    Input:
        dep_graph (FeatureDependencyGraph): Feature DAG with cycle/dependency checks.
        gap_report (CapabilityGapReport): Detected missing or unobservable capabilities.
        perception_plan (PerceptionPipelinePlan): Generated tool composition plan.
        verification_plan (VerificationPlan): Module 08 declarative math verification plan.
        cap_registry (CapabilityRegistry): Allowlisted local perception capability registry.
        math_registry (VerificationToolRegistry): Allowlisted Module 08 math DSL registry.

    Processing:
        1. Reject invalid or cyclic feature dependency graphs.
        2. Reject unknown/unapproved tool IDs inside `perception_plan.operations`.
        3. Enforce `execution_budget.max_operations` limit.
        4. Confirm all operation dependencies point to existing upstream operations.
        5. Validate the Module 08 `verification_plan` using `validate_verification_plan()`.
        6. Flag critical unsupported capabilities explicitly.

    Output:
        list[str]: Empty list when safe & executable; descriptive errors otherwise.

    Edge Cases Considered:
        - Blocks arbitrary tool names, excessive operation counts, and cloud leakage when
          `allow_cloud_calls=False`.
    """
    errors: list[str] = []

    if not dep_graph.is_valid:
        errors.extend(dep_graph.validation_errors)

    if len(perception_plan.operations) > perception_plan.execution_budget.max_operations:
        errors.append(
            f"Operation count ({len(perception_plan.operations)}) exceeds budget "
            f"({perception_plan.execution_budget.max_operations})."
        )

    seen_ops: set[str] = set()
    for op in perception_plan.operations:
        meta = cap_registry.get_tool(op.tool_id)
        if meta is None:
            errors.append(f"Unknown or unapproved perception tool '{op.tool_id}'.")
        elif meta.api_cost_usd > 0.0 and not perception_plan.execution_budget.allow_cloud_calls:
            errors.append(f"Paid/cloud tool '{op.tool_id}' blocked by execution budget.")
        for dep in op.dependencies:
            if dep not in seen_ops:
                errors.append(
                    f"Operation '{op.operation_id}' depends on missing/later op '{dep}'."
                )
        seen_ops.add(op.operation_id)

    if not gap_report.all_critical_supported:
        for gap in gap_report.gaps:
            errors.append(
                f"Critical capability gap on '{gap.feature_id}': {gap.status.value} ({gap.detail})"
            )

    errors.extend(validate_verification_plan(verification_plan, math_registry))
    return errors
