"""Dynamic mathematical strategy generator reusing Module 08 VerificationPlan & DSL."""

from __future__ import annotations

from backend.app.modules.m08_skill_verification.enums import (
    CriterionValidationStatus,
    VerificationCategory,
)
from backend.app.modules.m08_skill_verification.schemas import (
    ConstraintSpecification,
    LossComponentSpecification,
    VerificationPlan,
)
from backend.app.modules.m09_skill_generalization.schemas import (
    CapabilityGapReport,
    FeatureRequirement,
    LearningObjectiveInput,
)


def generate_mathematical_strategy(
    objective: LearningObjectiveInput,
    requirements: list[FeatureRequirement],
    gap_report: CapabilityGapReport,
) -> VerificationPlan:
    """
    Input:
        objective (LearningObjectiveInput): Source-grounded task objective and expected values.
        requirements (list[FeatureRequirement]): Discovered observable feature requirements.
        gap_report (CapabilityGapReport): Supported vs. unsupported capabilities report.

    Processing:
        1. Map each supported feature requirement that has a measurable expectation into an
           allowlisted Module 08 `LossComponentSpecification` or `ConstraintSpecification`.
        2. Normalize weights so active loss components sum to `1.0` when present.
        3. Reuse Module 08 `VerificationPlan` directly (zero duplicate loss executor!).

    Output:
        VerificationPlan: Validated declarative plan consumable by `AMVEService.execute_plan()`.

    Edge Cases Considered:
        - Marks plans `PROVISIONAL` when thresholds are generated without empirical calibration.
        - Never invents numeric expected thresholds if the objective omits them; adds defaults
          only as explicitly marked provisional targets.
    """
    req_features: list[str] = []
    constraints: list[ConstraintSpecification] = []
    raw_losses: list[LossComponentSpecification] = []
    selected_tools: list[str] = ["cv.quality_assessor"]
    limitations: list[str] = [
        "Thresholds and weights are provisional until empirically calibrated."
    ]
    exp = objective.expected_values

    for req in requirements:
        if req.feature_id not in gap_report.supported_features:
            if req.limitations:
                limitations.extend(req.limitations)
            continue

        if req.feature_id == "foreground_contour":
            selected_tools.append("cv.contour_extractor")
            req_features.append("contour_closed")
            constraints.append(
                ConstraintSpecification(
                    constraint_id="contour_present",
                    observed_key="contour_closed",
                    operator="is_true",
                    expected_value=True,
                    critical=True,
                    error_message="Clear shape/boundary camera mein band nahi dikh raha.",
                    geometry_key="shape_bbox",
                )
            )
        elif req.feature_id == "contour_circularity":
            req_features.append("circularity")
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="circularity_loss",
                    operation="circularity_loss",
                    expected_key="circularity",
                    observed_key="circularity",
                    normalizer=1.0,
                    weight=1.0,
                    acceptable_max_loss=0.25,
                    geometry_key="shape_bbox",
                    correction_objective="Shape ko aur gol (round) banao.",
                )
            )
        elif req.feature_id == "polygon_corners" and "corner_count" in exp:
            selected_tools.append("cv.polygon_corner_extractor")
            req_features.append("corner_count")
            constraints.append(
                ConstraintSpecification(
                    constraint_id="corner_count_match",
                    observed_key="corner_count",
                    operator="eq",
                    expected_value=int(exp["corner_count"]),
                    critical=True,
                    error_message=(
                        f"Shape mein {int(exp['corner_count'])} corners (kone) hone chahiye."
                    ),
                    geometry_key="shape_bbox",
                )
            )
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="corner_count_loss",
                    operation="boolean_mismatch",
                    expected_key="corner_count",
                    observed_key="corner_count",
                    normalizer=1.0,
                    weight=1.0,
                    acceptable_max_loss=0.0,
                    geometry_key="shape_bbox",
                    correction_objective=(
                        f"Shape mein {int(exp['corner_count'])} corners (kone) hone chahiye."
                    ),
                )
            )
        elif req.feature_id == "corner_alignment":
            selected_tools.append("cv.alignment_geometry")
            req_features.append("alignment_distance")
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="corner_alignment_loss",
                    operation="normalized_abs_error",
                    expected_key="alignment_distance",
                    observed_key="alignment_distance",
                    normalizer=0.25,
                    weight=1.0,
                    acceptable_max_loss=0.30,
                    geometry_key="shape_bbox",
                    correction_objective="Corners ko aur barabar align karo.",
                )
            )
        elif req.feature_id == "dominant_orientation":
            selected_tools.append("cv.alignment_geometry")
            req_features.append("orientation_deg")
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="orientation_angle_loss",
                    operation="angular_deviation",
                    expected_key="orientation_deg",
                    observed_key="orientation_deg",
                    normalizer=45.0,
                    weight=1.0,
                    acceptable_max_loss=0.25,
                    geometry_key="shape_bbox",
                    correction_objective="Edge ka angle reference direction ke barabar rakho.",
                )
            )
        elif req.feature_id == "bilateral_symmetry":
            selected_tools.append("cv.alignment_geometry")
            req_features.append("symmetry_score")
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="symmetry_deviation_loss",
                    operation="normalized_abs_error",
                    expected_key="symmetry_score",
                    observed_key="symmetry_score",
                    normalizer=0.5,
                    weight=1.0,
                    acceptable_max_loss=0.30,
                    geometry_key="shape_bbox",
                    correction_objective="Dono taraf ka pattern aur symmetrical (barabar) banao.",
                )
            )
        elif req.feature_id == "color_regions" and "color_region_count" in exp:
            selected_tools.append("cv.color_region_extractor")
            req_features.append("color_region_count")
            raw_losses.append(
                LossComponentSpecification(
                    loss_id="color_region_count_loss",
                    operation="normalized_abs_error",
                    expected_key="color_region_count",
                    observed_key="color_region_count",
                    normalizer=max(1.0, float(exp["color_region_count"])),
                    weight=1.0,
                    acceptable_max_loss=0.25,
                    geometry_key="shape_bbox",
                    correction_objective="Required rangon (colors) ke regions poore banao.",
                )
            )

    if raw_losses:
        w = round(1.0 / len(raw_losses), 4)
        for lc in raw_losses:
            lc.weight = w

    return VerificationPlan(
        skill_id=objective.skill_id,
        task_id=objective.task_id,
        step_id=objective.step_id,
        expected_state_id=objective.expected_state_id or f"exp_{objective.task_id}",
        verification_categories=[VerificationCategory.GEOMETRIC, VerificationCategory.SPATIAL],
        required_features=req_features,
        selected_tools=sorted(set(selected_tools)),
        critical_constraints=constraints,
        loss_components=raw_losses,
        validation_status=CriterionValidationStatus.PROVISIONAL,
        limitations=sorted(set(limitations)),
    )
