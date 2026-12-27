"""AMVE verification executor uniting plans, loss DSL, critical rules, and localization."""

from __future__ import annotations

import time
from typing import Any

from backend.app.modules.m08_skill_verification.enums import (
    GeometryType,
    LocalizationStatus,
    SkillVerdict,
)
from backend.app.modules.m08_skill_verification.loss_dsl import (
    calculate_composite_loss,
    evaluate_component_loss,
    evaluate_constraint,
    validate_verification_plan,
)
from backend.app.modules.m08_skill_verification.planner import (
    VerificationPlanCache,
    VerificationStrategyPlanner,
)
from backend.app.modules.m08_skill_verification.schemas import (
    LocalizedSkillError,
    SkillVerificationResult,
    VerificationPlan,
)
from backend.app.modules.m08_skill_verification.tool_registry import VerificationToolRegistry


class AMVEService:
    """Reusable deterministic executor verifying physical and structured learner outcomes."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Instantiate tool registry, strategy planner, and versioned plan cache.

        Output:
            None.

        Edge Cases Considered:
            - Zero cloud/LLM calls inside deterministic verification execution.
        """
        self.registry = VerificationToolRegistry()
        self.planner = VerificationStrategyPlanner(self.registry)
        self.plan_cache = VerificationPlanCache()

    def execute_plan(
        self,
        session_id: str,
        plan: VerificationPlan,
        expected_features: dict[str, Any],
        observed_features: dict[str, Any],
        observed_state_id: str = "",
        frame_id: str = "",
        source_generation: int = 1,
        action_in_progress: bool = False,
    ) -> SkillVerificationResult:
        """
        Input:
            session_id (str): Active learner session ID.
            plan (VerificationPlan): Validated declarative verification plan.
            expected_features (dict[str, Any]): Reference expected values.
            observed_features (dict[str, Any]): Actual extracted features (never copied!).
            observed_state_id (str): Observed state provenance identifier.
            frame_id (str): Source frame ID backing these measurements.
            source_generation (int): Active source generation.
            action_in_progress (bool): When True, return `IN_PROGRESS` without penalizing.

        Processing:
            1. Validate plan against allowlisted registry ops (zero arbitrary code!).
            2. If `action_in_progress=True`, emit `IN_PROGRESS` immediately.
            3. Evaluate every critical constraint independently.
            4. Evaluate every normalized loss component + evidence coverage.
            5. Resolve final verdict: critical failure ALWAYS overrides low average loss!
            6. Localize failing constraints/components with accessible annotations.

        Output:
            SkillVerificationResult:
                Verdict, composite/component losses, coverage, localized errors,
                accessible annotations, and spoken feedback.

        Edge Cases Considered:
            - Low composite loss with a failed critical constraint (e.g. writing B for A)
              still produces `INCORRECT`.
            - Missing critical evidence produces `INSUFFICIENT_EVIDENCE` (never zero loss).
            - Unlocalizable errors omit coordinates instead of inventing them.
        """
        t0 = time.perf_counter()
        validation_errors = validate_verification_plan(plan, self.registry)
        if validation_errors:
            return SkillVerificationResult(
                plan_id=plan.plan_id,
                plan_version=plan.version,
                session_id=session_id,
                task_id=plan.task_id,
                step_id=plan.step_id,
                expected_state_id=plan.expected_state_id,
                observed_state_id=observed_state_id,
                verdict=SkillVerdict.UNSUPPORTED,
                verification_latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                limitations=validation_errors,
            )

        if action_in_progress:
            return SkillVerificationResult(
                plan_id=plan.plan_id,
                plan_version=plan.version,
                session_id=session_id,
                task_id=plan.task_id,
                step_id=plan.step_id,
                expected_state_id=plan.expected_state_id,
                observed_state_id=observed_state_id,
                verdict=SkillVerdict.IN_PROGRESS,
                verification_latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                limitations=["Action still in progress; awaiting completion evidence."],
            )

        con_results = [evaluate_constraint(c, observed_features) for c in plan.critical_constraints]
        loss_results = [
            evaluate_component_loss(lc, expected_features, observed_features, self.registry)
            for lc in plan.loss_components
        ]
        composite_loss, coverage = calculate_composite_loss(
            loss_results, renormalize_optional=plan.renormalize_optional_weights
        )

        missing_req = [f for f in plan.required_features if observed_features.get(f) is None]
        localized_errors: list[LocalizedSkillError] = []
        annotations: list[dict[str, Any]] = []

        # Localize failed critical constraints
        critical_failed = False
        critical_missing = False
        for c_spec, c_res in zip(plan.critical_constraints, con_results, strict=True):
            if c_spec.critical and not c_res.available:
                critical_missing = True
            elif c_spec.critical and c_res.passed is False:
                critical_failed = True
                geom = (
                    observed_features.get(c_spec.geometry_key)
                    if c_spec.geometry_key
                    else None
                )
                is_loc = isinstance(geom, dict)
                localized_errors.append(
                    LocalizedSkillError(
                        component_loss_id=c_spec.constraint_id,
                        feature_id=c_spec.observed_key,
                        error_type="CRITICAL_CONSTRAINT_VIOLATION",
                        expected_value=c_spec.expected_value,
                        observed_value=c_res.observed_value,
                        observed_geometry=geom if is_loc else None,
                        geometry_type=GeometryType.BOUNDING_BOX,
                        source_frame_id=frame_id,
                        source_generation=source_generation,
                        severity="CRITICAL",
                        correction_objective=c_spec.error_message,
                        localization_status=(
                            LocalizationStatus.LOCALIZED
                            if is_loc
                            else LocalizationStatus.UNLOCALIZED
                        ),
                    )
                )
                if is_loc:
                    annotations.append(
                        {
                            "annotation_type": "ERROR_REGION",
                            "badge_label": "FIX",
                            "normalized_box": geom,
                            "visual_style": {
                                "stroke": "#fb7185",
                                "fill": "rgba(251, 113, 133, 0.18)",
                                "strokeWidth": 3,
                                "strokeDash": "8 4",
                                "badgeLabel": "FIX",
                            },
                        }
                    )

        # Localize failed loss components
        component_failed = False
        for l_spec, l_res in zip(plan.loss_components, loss_results, strict=True):
            if l_res.available and l_res.passed is False:
                component_failed = True
                geom = (
                    observed_features.get(l_spec.geometry_key)
                    if l_spec.geometry_key
                    else None
                )
                is_loc = isinstance(geom, dict)
                localized_errors.append(
                    LocalizedSkillError(
                        component_loss_id=l_spec.loss_id,
                        feature_id=l_spec.observed_key,
                        error_type="EXCESS_DEVIATION",
                        expected_value=l_res.expected_value,
                        observed_value=l_res.observed_value,
                        normalized_loss=l_res.normalized_loss,
                        observed_geometry=geom if is_loc else None,
                        geometry_type=GeometryType.BOUNDING_BOX,
                        source_frame_id=frame_id,
                        source_generation=source_generation,
                        severity="MODERATE",
                        correction_objective=l_spec.correction_objective,
                        localization_status=(
                            LocalizationStatus.LOCALIZED
                            if is_loc
                            else LocalizationStatus.UNLOCALIZED
                        ),
                    )
                )
                if is_loc:
                    annotations.append(
                        {
                            "annotation_type": "ERROR_REGION",
                            "badge_label": "ADJUST",
                            "normalized_box": geom,
                            "visual_style": {
                                "stroke": "#fbbf24",
                                "fill": "rgba(251, 191, 36, 0.16)",
                                "strokeWidth": 3,
                                "strokeDash": "10 5",
                                "badgeLabel": "ADJUST",
                            },
                        }
                    )

        # Resolve final verdict honestly (critical failure NEVER masked by low loss!)
        if critical_failed:
            verdict = SkillVerdict.INCORRECT
        elif critical_missing or (
            missing_req and not any(c.passed is False for c in con_results if c.available)
        ):
            verdict = SkillVerdict.INSUFFICIENT_EVIDENCE
        elif composite_loss is None or coverage < plan.min_evidence_coverage:
            verdict = SkillVerdict.UNCERTAIN
        elif composite_loss <= plan.acceptable_composite_loss and not component_failed:
            verdict = SkillVerdict.CORRECT
        elif any(r.passed for r in loss_results if r.available):
            verdict = SkillVerdict.PARTIALLY_CORRECT
        else:
            verdict = SkillVerdict.INCORRECT

        spoken = ""
        if verdict == SkillVerdict.CORRECT:
            spoken = "Bahut badhiya! Bilkul sahi banaya hai."
        elif localized_errors:
            spoken = localized_errors[0].correction_objective
        elif verdict == SkillVerdict.INSUFFICIENT_EVIDENCE:
            spoken = "Camera mein sahi se dikh nahi raha, thoda saaf dikhaiye."

        return SkillVerificationResult(
            plan_id=plan.plan_id,
            plan_version=plan.version,
            session_id=session_id,
            task_id=plan.task_id,
            step_id=plan.step_id,
            expected_state_id=plan.expected_state_id,
            observed_state_id=observed_state_id,
            verdict=verdict,
            composite_loss=composite_loss,
            component_losses=loss_results,
            critical_constraint_results=con_results,
            evidence_coverage=coverage,
            missing_required_features=missing_req,
            localized_errors=localized_errors,
            corrective_annotations=annotations,
            spoken_feedback=spoken,
            frame_ids=[frame_id] if frame_id else [],
            verification_latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            limitations=list(plan.limitations),
        )
