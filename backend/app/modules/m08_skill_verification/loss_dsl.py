"""Safe declarative Loss Function DSL validator, executor, and critical constraint checker."""

from __future__ import annotations

from typing import Any

from backend.app.modules.m08_skill_verification.schemas import (
    ComponentLossResult,
    ConstraintResult,
    ConstraintSpecification,
    LossComponentSpecification,
    VerificationPlan,
)
from backend.app.modules.m08_skill_verification.tool_registry import VerificationToolRegistry

_ALLOWED_CONSTRAINT_OPS = {"eq", "ne", "gte", "lte", "between", "is_true"}


def validate_verification_plan(
    plan: VerificationPlan,
    registry: VerificationToolRegistry,
) -> list[str]:
    """
    Input:
        plan (VerificationPlan):
            Candidate declarative verification plan to validate before execution.
        registry (VerificationToolRegistry):
            Registry of allowlisted math operations and registered perception tools.

    Processing:
        1. Verify every loss component references an allowlisted math operation.
        2. Verify weights are non-negative and normalizers are positive.
        3. Verify every critical constraint uses an allowlisted operator.
        4. Reject duplicate `loss_id` or `constraint_id` entries.

    Output:
        list[str]:
            List of validation error messages (empty list means valid).

    Edge Cases Considered:
        - Blocks arbitrary expression strings, negative weights, and unsupported tools.
    """
    errors: list[str] = []
    seen_losses: set[str] = set()
    for comp in plan.loss_components:
        if comp.loss_id in seen_losses:
            errors.append(f"Duplicate loss_id '{comp.loss_id}'.")
        seen_losses.add(comp.loss_id)
        if registry.get_math_op(comp.operation) is None:
            errors.append(f"Unsupported loss operation '{comp.operation}' in '{comp.loss_id}'.")
        if comp.weight < 0:
            errors.append(f"Negative weight in loss '{comp.loss_id}'.")
        if comp.normalizer <= 0:
            errors.append(f"Non-positive normalizer in loss '{comp.loss_id}'.")

    seen_constraints: set[str] = set()
    for con in plan.critical_constraints:
        if con.constraint_id in seen_constraints:
            errors.append(f"Duplicate constraint_id '{con.constraint_id}'.")
        seen_constraints.add(con.constraint_id)
        if con.operator not in _ALLOWED_CONSTRAINT_OPS:
            errors.append(
                f"Unsupported constraint operator '{con.operator}' in '{con.constraint_id}'."
            )
    return errors


def evaluate_component_loss(
    spec: LossComponentSpecification,
    expected_features: dict[str, Any],
    observed_features: dict[str, Any],
    registry: VerificationToolRegistry,
) -> ComponentLossResult:
    """
    Input:
        spec (LossComponentSpecification):
            Declarative loss specification.
        expected_features (dict[str, Any]):
            Reference expected-state feature values.
        observed_features (dict[str, Any]):
            Actual observed feature values extracted from perception.
        registry (VerificationToolRegistry):
            Registry holding allowlisted math operations.

    Processing:
        1. Verify both expected and observed keys exist and are non-None.
        2. Never assign zero loss to missing/unobservable features.
        3. Invoke allowlisted math op inside try/except for numerical stability.

    Output:
        ComponentLossResult:
            Individual normalized loss result with explicit availability & pass status.

    Edge Cases Considered:
        - Returns `available=False, normalized_loss=None` for missing data or math errors.
    """
    op_fn = registry.get_math_op(spec.operation)
    if op_fn is None:
        return ComponentLossResult(
            loss_id=spec.loss_id,
            operation=spec.operation,
            weight=spec.weight,
            critical=spec.critical,
            available=False,
            limitations=[f"Unsupported operation '{spec.operation}'."],
        )

    if spec.expected_key not in expected_features or spec.observed_key not in observed_features:
        return ComponentLossResult(
            loss_id=spec.loss_id,
            operation=spec.operation,
            expected_value=expected_features.get(spec.expected_key),
            observed_value=observed_features.get(spec.observed_key),
            weight=spec.weight,
            critical=spec.critical,
            available=False,
            limitations=["Missing expected or observed feature; zero loss NOT assumed."],
        )

    exp_val = expected_features[spec.expected_key]
    obs_val = observed_features[spec.observed_key]
    if exp_val is None or obs_val is None:
        return ComponentLossResult(
            loss_id=spec.loss_id,
            operation=spec.operation,
            expected_value=exp_val,
            observed_value=obs_val,
            weight=spec.weight,
            critical=spec.critical,
            available=False,
            limitations=["Null expected or observed feature value."],
        )

    try:
        loss_val = round(op_fn(exp_val, obs_val, spec.normalizer), 4)
    except Exception as exc:
        return ComponentLossResult(
            loss_id=spec.loss_id,
            operation=spec.operation,
            expected_value=exp_val,
            observed_value=obs_val,
            weight=spec.weight,
            critical=spec.critical,
            available=False,
            limitations=[f"Mathematical evaluation error: {exc}"],
        )

    return ComponentLossResult(
        loss_id=spec.loss_id,
        operation=spec.operation,
        expected_value=exp_val,
        observed_value=obs_val,
        normalized_loss=loss_val,
        weight=spec.weight,
        critical=spec.critical,
        passed=loss_val <= spec.acceptable_max_loss,
        available=True,
    )


def evaluate_constraint(
    spec: ConstraintSpecification,
    observed_features: dict[str, Any],
) -> ConstraintResult:
    """
    Input:
        spec (ConstraintSpecification):
            Hard boolean or numeric range constraint.
        observed_features (dict[str, Any]):
            Actual observed features dictionary.

    Processing:
        1. Return `available=False` when the required observed key is missing or None.
        2. Evaluate the allowlisted operator (`eq`, `ne`, `gte`, `lte`, `between`, `is_true`).

    Output:
        ConstraintResult:
            Structured pass/fail/unavailable constraint result.

    Edge Cases Considered:
        - Case-insensitive comparison for string labels (e.g. `"A"` == `"a"`).
        - Unobservable critical constraints remain `passed=None` (never assumed True).
    """
    if spec.observed_key not in observed_features or observed_features[spec.observed_key] is None:
        return ConstraintResult(
            constraint_id=spec.constraint_id,
            observed_key=spec.observed_key,
            expected_value=spec.expected_value,
            critical=spec.critical,
            available=False,
            passed=None,
            error_message=spec.error_message,
        )

    obs = observed_features[spec.observed_key]
    exp = spec.expected_value
    passed = False
    if spec.operator == "eq":
        if isinstance(obs, str) or isinstance(exp, str):
            passed = str(obs).strip().lower() == str(exp).strip().lower()
        else:
            passed = bool(obs == exp)
    elif spec.operator == "ne":
        passed = bool(obs != exp)
    elif spec.operator == "is_true":
        passed = bool(obs is True)
    elif spec.operator == "gte":
        passed = float(obs) >= float(exp)
    elif spec.operator == "lte":
        passed = float(obs) <= float(exp)
    elif spec.operator == "between" and spec.max_value is not None:
        passed = float(exp) <= float(obs) <= float(spec.max_value)

    return ConstraintResult(
        constraint_id=spec.constraint_id,
        observed_key=spec.observed_key,
        observed_value=obs,
        expected_value=exp,
        critical=spec.critical,
        available=True,
        passed=passed,
        error_message="" if passed else spec.error_message,
    )


def calculate_composite_loss(
    results: list[ComponentLossResult],
    renormalize_optional: bool = True,
) -> tuple[float | None, float]:
    """
    Input:
        results (list[ComponentLossResult]):
            Evaluated component losses including `available`, `weight`, and `normalized_loss`.
        renormalize_optional (bool):
            Whether available weights are renormalized when optional components are absent.

    Processing:
        1. Filter to available components with finite normalized loss and positive weight.
        2. Compute `evidence_coverage = evaluated_count / total_count`.
        3. Compute weighted mean loss (renormalizing over available weights if permitted).

    Output:
        tuple[float | None, float]:
            `(composite_loss, evidence_coverage)` where `composite_loss` is None when
            zero weighted components are available.

    Edge Cases Considered:
        - Empty list yields `(None, 0.0)`.
        - Zero total weight returns `(None, coverage)` without division by zero.
    """
    if not results:
        return None, 0.0
    available = [
        r for r in results if r.available and r.normalized_loss is not None and r.weight > 0
    ]
    coverage = round(len(available) / float(len(results)), 3)
    if not available:
        return None, 0.0

    total_w = sum(r.weight for r in available)
    if total_w <= 0:
        return None, coverage
    weighted_sum = sum(r.weight * float(r.normalized_loss) for r in available)
    denom = total_w if renormalize_optional else sum(r.weight for r in results)
    if denom <= 0:
        return None, coverage
    return round(weighted_sum / denom, 4), coverage
