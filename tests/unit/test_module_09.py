"""Unit tests for Module 09 feature discovery, DAG, capabilities, validation, and safety."""

from __future__ import annotations

import numpy as np
from backend.app.modules.m09_skill_generalization.capabilities.capability_gap_analyzer import (
    analyze_capability_gaps,
    build_expansion_proposals,
)
from backend.app.modules.m09_skill_generalization.capabilities.capability_index import (
    CapabilityRegistry,
)
from backend.app.modules.m09_skill_generalization.config import GeneralizationConfig
from backend.app.modules.m09_skill_generalization.discovery.feature_dependency_graph import (
    build_feature_dependency_graph,
)
from backend.app.modules.m09_skill_generalization.enums import CapabilityStatus, ExecutionMode
from backend.app.modules.m09_skill_generalization.schemas import (
    ExecutionEnvironment,
    FeatureRequirement,
    LearningObjectiveInput,
)
from backend.app.modules.m09_skill_generalization.service import SkillGeneralizationService
from backend.app.modules.m09_skill_generalization.validation.pipeline_validator import (
    validate_generalized_bundle,
)


def test_dependency_graph_detects_missing_and_circular_dependencies() -> None:
    """
    Input:
        Feature requirement lists with a missing dependency and a 2-node cycle.

    Processing:
        1. Build DAG for missing dependency and assert invalid.
        2. Build DAG for circular dependency (`a -> b -> a`) and assert invalid.

    Output:
        None (asserts explicit validation errors).

    Edge Cases Considered:
        - Prevents silently executing malformed or cyclic perception plans.
    """
    missing = [
        FeatureRequirement(
            feature_id="child",
            semantic_name="child_feat",
            feature_type="CORNER",
            description="Depends on absent parent.",
            dependencies=["ghost_parent"],
        )
    ]
    g_miss = build_feature_dependency_graph(missing)
    assert not g_miss.is_valid
    assert any("Missing dependency" in e for e in g_miss.validation_errors)

    cyclic = [
        FeatureRequirement(
            feature_id="a",
            semantic_name="a",
            feature_type="CONTOUR",
            description="A depends on B.",
            dependencies=["b"],
        ),
        FeatureRequirement(
            feature_id="b",
            semantic_name="b",
            feature_type="CORNER",
            description="B depends on A.",
            dependencies=["a"],
        ),
    ]
    g_cyc = build_feature_dependency_graph(cyclic)
    assert not g_cyc.is_valid
    assert any("Circular dependency" in e for e in g_cyc.validation_errors)


def test_capability_gap_analysis_flags_unobservable_and_missing_calibration() -> None:
    """
    Input:
        Feature requirements requesting an unobservable internal thickness and a
        calibrated mm dimension without a reference scale.

    Processing:
        1. Run `analyze_capability_gaps()` under default uncalibrated RGB environment.
        2. Generate offline `NOT_APPROVED` expansion proposals.

    Output:
        None (asserts honest gap statuses and non-approved proposals).

    Edge Cases Considered:
        - Never claims RGB camera can observe opaque interiors or uncalibrated mm.
    """
    reg = CapabilityRegistry()
    env = ExecutionEnvironment(available_modalities=["rgb_camera"], has_reference_calibration=False)
    reqs = [
        FeatureRequirement(
            feature_id="thick",
            semantic_name="internal_thickness",
            feature_type="FUNCTIONAL_OUTCOME",
            description="Opaque interior thickness.",
            required_capabilities=["measure_internal_thickness"],
            observable=False,
            critical=True,
        ),
        FeatureRequirement(
            feature_id="mm_len",
            semantic_name="calibrated_length",
            feature_type="SIZE",
            description="Exact length in mm.",
            required_capabilities=["extract_closed_contours"],
            calibration_requirements=["reference_scale_object"],
            critical=True,
        ),
    ]
    report = analyze_capability_gaps(reqs, reg, env)
    assert not report.all_critical_supported
    assert report.feature_statuses["thick"] == CapabilityStatus.UNOBSERVABLE_WITH_CURRENT_SENSORS
    assert report.feature_statuses["mm_len"] == CapabilityStatus.SUPPORTED_WITH_CALIBRATION

    proposals = build_expansion_proposals(report)
    assert len(proposals) == 2
    assert all(p.deployment_status == "NOT_APPROVED" for p in proposals)


def test_feature_flag_protection_and_shadow_mode_silence() -> None:
    """
    Input:
        `SkillGeneralizationService` under disabled default flag and under shadow mode.

    Processing:
        1. Verify disabled flag keeps `handwriting_a` and unfamiliar skills on `EXISTING`.
        2. Verify shadow mode suppresses `spoken_feedback` and `corrective_annotations`.

    Output:
        None (asserts zero duplicate learner-facing output and protected baseline routing).

    Edge Cases Considered:
        - Protects known baseline skills unless explicitly promoted.
    """
    default_svc = SkillGeneralizationService(
        config=GeneralizationConfig(dynamic_skill_generalization_enabled=False)
    )
    assert default_svc.resolve_execution_mode("handwriting_a") == ExecutionMode.EXISTING
    assert default_svc.resolve_execution_mode("paper_fold") == ExecutionMode.EXISTING

    shadow_svc = SkillGeneralizationService(
        config=GeneralizationConfig(
            dynamic_skill_generalization_enabled=True,
            execution_mode=ExecutionMode.SHADOW_EVALUATION,
        )
    )
    assert shadow_svc.resolve_execution_mode("handwriting_a") == ExecutionMode.EXISTING
    assert shadow_svc.resolve_execution_mode("paper_fold") == ExecutionMode.SHADOW_EVALUATION

    obj = LearningObjectiveInput(
        skill_id="paper_fold",
        task_id="fold_square",
        objective_text="Create a clear square shape with 4 corners.",
        expected_values={"corner_count": 4},
    )
    bundle = shadow_svc.prepare_plan(obj)
    img = np.full((240, 240, 3), 255, dtype=np.uint8)
    out = shadow_svc.execute_bundle_on_frame(bundle, img, {"corner_count": 4})
    assert out["shadow_suppressed"] is True
    assert out["result"].spoken_feedback == ""
    assert out["result"].corrective_annotations == []


def test_validator_rejects_unknown_tool_and_cache_invalidates_on_version() -> None:
    """
    Input:
        A prepared generalized bundle mutated with an unapproved tool ID and version bump.

    Processing:
        1. Confirm validator rejects unknown tool IDs.
        2. Confirm `GeneralizedPlanCache.get()` invalidates when `expected_state_version` changes.

    Output:
        None (asserts strict allowlist and cache invalidation).

    Edge Cases Considered:
        - Prevents stale or tampered plans from ever executing.
    """
    svc = SkillGeneralizationService()
    obj = LearningObjectiveInput(
        skill_id="craft_geo",
        task_id="triangle_step",
        objective_text="Draw a closed shape with 3 corners.",
        expected_values={"corner_count": 3},
    )
    bundle = svc.prepare_plan(obj, expected_state_version=1)
    assert bundle.is_executable
    # Cache hit on same version
    assert svc.cache.get("default_learner", "craft_geo", "triangle_step", "S1", 1, 1, "1.0.0")
    # Cache miss / invalidated on new version
    assert (
        svc.cache.get("default_learner", "craft_geo", "triangle_step", "S1", 2, 1, "1.0.0") is None
    )

    tampered = bundle.perception_plan.model_copy(deep=True)
    tampered.operations[0].tool_id = "evil.shell_exec"
    errs = validate_generalized_bundle(
        bundle.dependency_graph,
        bundle.gap_report,
        tampered,
        bundle.verification_plan,
        svc.capability_registry,
        svc.amve.registry,
    )
    assert any("Unknown or unapproved" in e for e in errs)
