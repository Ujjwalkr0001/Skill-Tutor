"""Unit tests for Module 08 AMVE tool registry, safe loss DSL, and critical constraints."""

from __future__ import annotations

import pytest
from backend.app.modules.m08_skill_verification.enums import SkillVerdict
from backend.app.modules.m08_skill_verification.loss_dsl import (
    calculate_composite_loss,
    validate_verification_plan,
)
from backend.app.modules.m08_skill_verification.schemas import (
    ComponentLossResult,
    LossComponentSpecification,
    VerificationPlan,
)
from backend.app.modules.m08_skill_verification.service import AMVEService
from backend.app.modules.m08_skill_verification.tool_registry import (
    op_angular_deviation,
    op_circularity_loss,
    op_cv_uniformity_loss,
    op_euclidean_distance,
    op_normalized_abs_error,
    op_ratio_deviation,
)
from pydantic import ValidationError


def test_allowlisted_math_operations_and_edge_cases() -> None:
    """
    Input:
        Representative valid and degenerate inputs for AMVE math operations.

    Processing:
        1. Verify wrap-around angular deviation (`359 deg` vs `1 deg` = 2 deg).
        2. Verify CV uniformity loss over uniform and non-uniform stitch lengths.
        3. Verify circularity, euclidean distance, ratio deviation, and abs error.
        4. Confirm zero/empty degenerate inputs raise explicit `ValueError`.

    Output:
        None (asserts numerical accuracy and stability).

    Edge Cases Considered:
        - Prevents NaN, Inf, and division-by-zero propagation.
    """
    assert op_normalized_abs_error(0.5, 0.75, 0.5) == pytest.approx(0.5)
    assert op_ratio_deviation(1.0, 1.2, 0.5) == pytest.approx(0.4)
    assert op_angular_deviation(359.0, 1.0, 20.0) == pytest.approx(0.1)
    assert op_euclidean_distance([0, 0], [3, 4], 10.0) == pytest.approx(0.5)
    assert op_circularity_loss(1.0, 0.85, 1.0) == pytest.approx(0.15)
    assert op_cv_uniformity_loss(0.0, [10.0, 10.0, 10.0], 0.5) == 0.0
    assert op_cv_uniformity_loss(0.0, [5.0, 15.0, 25.0], 1.0) > 0.4

    with pytest.raises(ValueError):
        op_normalized_abs_error(1.0, 2.0, 0.0)
    with pytest.raises(ValueError):
        op_cv_uniformity_loss(0.0, [10.0], 0.5)


def test_dsl_rejects_arbitrary_operations_and_negative_weights() -> None:
    """
    Input:
        Verification plan containing an unregistered expression name and negative weight.

    Processing:
        1. Validate plan via `validate_verification_plan()`.
        2. Execute plan via `AMVEService.execute_plan()` and verify `UNSUPPORTED` verdict.

    Output:
        None (asserts explicit rejection with zero dynamic execution).

    Edge Cases Considered:
        - Blocks arbitrary Python code or `eval` injection attempts cleanly.
    """
    svc = AMVEService()
    with pytest.raises(ValidationError):
        LossComponentSpecification(
            loss_id="neg_w",
            operation="normalized_abs_error",
            expected_key="a",
            observed_key="b",
            weight=-0.5,
        )

    bad_plan = VerificationPlan(
        skill_id="test",
        task_id="t1",
        step_id="s1",
        loss_components=[
            LossComponentSpecification(
                loss_id="bad_op",
                operation="__import__('os').system",
                expected_key="a",
                observed_key="b",
                weight=0.5,
            )
        ],
    )
    errs = validate_verification_plan(bad_plan, svc.registry)
    assert len(errs) >= 1

    res = svc.execute_plan("s1", bad_plan, {"a": 1}, {"b": 1})
    assert res.verdict == SkillVerdict.UNSUPPORTED


def test_critical_failure_overrides_low_composite_loss_and_missing_evidence() -> None:
    """
    Input:
        Handwriting Capital A plan evaluated against letter B (low geometric loss) and
        against missing required evidence.

    Processing:
        1. Evaluate letter B with exact ideal crossbar height and ratio -> MUST be `INCORRECT`.
        2. Evaluate empty observations -> MUST be `INSUFFICIENT_EVIDENCE` (never zero loss).
        3. Evaluate `IN_PROGRESS` action -> MUST be `IN_PROGRESS`.

    Output:
        None (asserts strict separation of critical rules, coverage, and lifecycle).

    Edge Cases Considered:
        - Low weighted average loss never masks wrong character identity.
    """
    svc = AMVEService()
    plan = svc.planner.build_handwriting_letter_a_plan()
    expected = {"crossbar_relative_height": 0.58, "aspect_ratio": 0.85}

    res_b = svc.execute_plan(
        "s1",
        plan,
        expected,
        {
            "character_identity": "B",
            "has_crossbar": True,
            "crossbar_relative_height": 0.58,
            "aspect_ratio": 0.85,
            "character_bbox": {"nx1": 0.2, "ny1": 0.2, "nx2": 0.5, "ny2": 0.7},
        },
        frame_id="f1",
    )
    assert res_b.verdict == SkillVerdict.INCORRECT
    assert res_b.composite_loss == 0.0
    assert len(res_b.localized_errors) == 1
    assert len(res_b.corrective_annotations) == 1

    res_missing = svc.execute_plan("s1", plan, expected, {})
    assert res_missing.verdict == SkillVerdict.INSUFFICIENT_EVIDENCE
    assert res_missing.evidence_coverage == 0.0

    res_prog = svc.execute_plan("s1", plan, expected, {}, action_in_progress=True)
    assert res_prog.verdict == SkillVerdict.IN_PROGRESS


def test_composite_loss_weight_renormalization() -> None:
    """
    Input:
        One available loss (`0.2`, weight `0.6`) and one unavailable optional loss (`0.4`).

    Processing:
        1. Call `calculate_composite_loss()` with renormalization enabled.

    Output:
        None (asserts composite equals `0.2` and coverage equals `0.5`).

    Edge Cases Considered:
        - Explicitly reports reduced evidence coverage instead of pretending full coverage.
    """
    comp, cov = calculate_composite_loss(
        [
            ComponentLossResult(
                loss_id="l1",
                operation="normalized_abs_error",
                normalized_loss=0.2,
                weight=0.6,
                available=True,
                passed=True,
            ),
            ComponentLossResult(
                loss_id="l2",
                operation="ratio_deviation",
                normalized_loss=None,
                weight=0.4,
                available=False,
            ),
        ],
        renormalize_optional=True,
    )
    assert comp == pytest.approx(0.2)
    assert cov == pytest.approx(0.5)
