"""Reusable dynamic verification strategy planner and versioned plan cache."""

from __future__ import annotations

import threading

from backend.app.modules.m08_skill_verification.enums import (
    CriterionValidationStatus,
    VerificationCategory,
)
from backend.app.modules.m08_skill_verification.loss_dsl import validate_verification_plan
from backend.app.modules.m08_skill_verification.schemas import (
    ConstraintSpecification,
    LossComponentSpecification,
    VerificationPlan,
)
from backend.app.modules.m08_skill_verification.tool_registry import VerificationToolRegistry


class VerificationPlanCache:
    """In-memory versioned cache preventing regeneration of plans during live execution."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize thread-safe cache keyed by `(skill_id, task_id, step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - Invalidates automatically when callers pass a newer `plan.version`.
        """
        self._lock = threading.Lock()
        self._plans: dict[tuple[str, str, str], VerificationPlan] = {}

    def put(self, plan: VerificationPlan) -> None:
        """
        Input:
            plan (VerificationPlan):
                Validated verification plan to cache.

        Processing:
            1. Store deep copy under `(skill_id, task_id, step_id)`.

        Output:
            None.

        Edge Cases Considered:
            - Overwrites older versions cleanly when criteria change.
        """
        with self._lock:
            self._plans[(plan.skill_id, plan.task_id, plan.step_id)] = plan.model_copy(deep=True)

    def get(self, skill_id: str, task_id: str, step_id: str) -> VerificationPlan | None:
        """
        Input:
            skill_id (str): Skill identifier.
            task_id (str): Task identifier.
            step_id (str): Step identifier.

        Processing:
            1. Return cached plan copy if present.

        Output:
            VerificationPlan | None: Cached plan or None on miss.

        Edge Cases Considered:
            - Deep copy prevents accidental mutation of cached definitions.
        """
        with self._lock:
            plan = self._plans.get((skill_id, task_id, step_id))
            return plan.model_copy(deep=True) if plan is not None else None


class VerificationStrategyPlanner:
    """Builds validated, declarative verification plans reusable across physical skills."""

    def __init__(self, registry: VerificationToolRegistry) -> None:
        """
        Input:
            registry (VerificationToolRegistry):
                Allowlisted tool and math operation registry used to validate plans.

        Processing:
            1. Store registry reference.

        Output:
            None.

        Edge Cases Considered:
            - Validates every produced plan before returning it to executors.
        """
        self._registry = registry

    def build_handwriting_letter_a_plan(
        self,
        task_id: str = "write_capital_a",
        step_id: str = "S1",
    ) -> VerificationPlan:
        """
        Input:
            task_id (str): Task identifier.
            step_id (str): Step identifier.

        Processing:
            1. Build a provisional declarative plan for Capital A with critical character
               identity constraint, crossbar presence, and relative height loss.
            2. Validate via `validate_verification_plan()`.

        Output:
            VerificationPlan: Validated reusable handwriting verification plan.

        Edge Cases Considered:
            - Writing B instead of A fails critical constraint even with low numeric loss.
        """
        plan = VerificationPlan(
            skill_id="handwriting",
            task_id=task_id,
            step_id=step_id,
            expected_state_id="exp_capital_a",
            verification_categories=[
                VerificationCategory.STRUCTURAL,
                VerificationCategory.GEOMETRIC,
            ],
            required_features=["character_identity", "has_crossbar", "crossbar_relative_height"],
            selected_tools=["cv.quality_assessor", "cv.handwriting_features"],
            critical_constraints=[
                ConstraintSpecification(
                    constraint_id="char_is_a",
                    observed_key="character_identity",
                    operator="eq",
                    expected_value="A",
                    critical=True,
                    error_message="Expected letter A, not a different character.",
                    geometry_key="character_bbox",
                ),
                ConstraintSpecification(
                    constraint_id="crossbar_present",
                    observed_key="has_crossbar",
                    operator="is_true",
                    expected_value=True,
                    critical=True,
                    error_message="Beech wali crossbar line missing hai.",
                    geometry_key="expected_crossbar_line",
                ),
            ],
            loss_components=[
                LossComponentSpecification(
                    loss_id="crossbar_position_loss",
                    operation="normalized_abs_error",
                    expected_key="crossbar_relative_height",
                    observed_key="crossbar_relative_height",
                    normalizer=0.5,
                    weight=0.6,
                    acceptable_max_loss=0.28,
                    geometry_key="crossbar_bbox",
                    correction_objective="Beech wali line thoda beech mein banao.",
                ),
                LossComponentSpecification(
                    loss_id="aspect_ratio_loss",
                    operation="ratio_deviation",
                    expected_key="aspect_ratio",
                    observed_key="aspect_ratio",
                    normalizer=0.8,
                    weight=0.4,
                    acceptable_max_loss=0.35,
                    optional=True,
                    geometry_key="character_bbox",
                    correction_objective="Akshar ke proportions thode balanced rakho.",
                ),
            ],
            validation_status=CriterionValidationStatus.PROVISIONAL,
            limitations=[
                "Stroke order is not inferred from a single static image.",
                "Weights and thresholds are provisional pending empirical calibration.",
            ],
        )
        errs = validate_verification_plan(plan, self._registry)
        if errs:
            raise ValueError(f"Invalid handwriting plan: {errs}")
        return plan

    def build_drawing_circle_plan(
        self,
        task_id: str = "draw_circle",
        step_id: str = "S1",
    ) -> VerificationPlan:
        """
        Input:
            task_id (str): Task identifier.
            step_id (str): Step identifier.

        Processing:
            1. Build a provisional declarative plan verifying closed contour + circularity
               using the shared tool registry and loss DSL.

        Output:
            VerificationPlan: Validated reusable drawing verification plan.

        Edge Cases Considered:
            - Handles open contours via critical `contour_closed` constraint.
        """
        plan = VerificationPlan(
            skill_id="drawing",
            task_id=task_id,
            step_id=step_id,
            expected_state_id="exp_circle",
            verification_categories=[VerificationCategory.GEOMETRIC],
            required_features=["contour_closed", "circularity"],
            selected_tools=["cv.quality_assessor", "cv.contour_extractor"],
            critical_constraints=[
                ConstraintSpecification(
                    constraint_id="contour_closed",
                    observed_key="contour_closed",
                    operator="is_true",
                    expected_value=True,
                    critical=True,
                    error_message="Circle poora band (closed) nahi hai.",
                    geometry_key="shape_bbox",
                )
            ],
            loss_components=[
                LossComponentSpecification(
                    loss_id="circularity_loss",
                    operation="circularity_loss",
                    expected_key="circularity",
                    observed_key="circularity",
                    normalizer=1.0,
                    weight=1.0,
                    acceptable_max_loss=0.25,
                    geometry_key="shape_bbox",
                    correction_objective="Outline ko aur gol (round) banao.",
                )
            ],
            validation_status=CriterionValidationStatus.PROVISIONAL,
        )
        errs = validate_verification_plan(plan, self._registry)
        if errs:
            raise ValueError(f"Invalid drawing plan: {errs}")
        return plan

    def build_running_stitch_plan(
        self,
        task_id: str = "running_stitch",
        step_id: str = "S1",
    ) -> VerificationPlan:
        """
        Input:
            task_id (str): Task identifier.
            step_id (str): Step identifier.

        Processing:
            1. Build a constrained provisional plan measuring stitch-length uniformity
               (coefficient of variation) and direction angle deviation.

        Output:
            VerificationPlan: Validated reusable embroidery verification plan.

        Edge Cases Considered:
            - Explicitly documents inability to verify thread tension or physical mm scale
              without calibration.
        """
        plan = VerificationPlan(
            skill_id="embroidery",
            task_id=task_id,
            step_id=step_id,
            expected_state_id="exp_running_stitch",
            verification_categories=[
                VerificationCategory.GEOMETRIC,
                VerificationCategory.SPATIAL,
            ],
            required_features=["stitch_lengths", "mean_stitch_angle_deg"],
            selected_tools=["cv.quality_assessor", "cv.stitch_segmenter"],
            loss_components=[
                LossComponentSpecification(
                    loss_id="stitch_length_uniformity_loss",
                    operation="cv_uniformity_loss",
                    expected_key="target_cv",
                    observed_key="stitch_lengths",
                    normalizer=0.5,
                    weight=0.65,
                    acceptable_max_loss=0.30,
                    geometry_key="outlier_stitch_bbox",
                    correction_objective="Sabhi stitches ki lambai barabar rakho.",
                ),
                LossComponentSpecification(
                    loss_id="direction_angle_loss",
                    operation="angular_deviation",
                    expected_key="target_angle_deg",
                    observed_key="mean_stitch_angle_deg",
                    normalizer=45.0,
                    weight=0.35,
                    acceptable_max_loss=0.25,
                    geometry_key="outlier_stitch_bbox",
                    correction_objective="Stitch ki line sidhi reference direction mein rakho.",
                ),
            ],
            validation_status=CriterionValidationStatus.PROVISIONAL,
            limitations=[
                "Cannot infer thread tension or hidden backside stitch structure.",
                "Measurements are pixel-relative ratios without reference calibration.",
            ],
        )
        errs = validate_verification_plan(plan, self._registry)
        if errs:
            raise ValueError(f"Invalid embroidery plan: {errs}")
        return plan
