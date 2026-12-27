"""Orchestrator uniting feature discovery, capability planning, caching, and safe execution."""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from backend.app.modules.m08_skill_verification.enums import SkillVerdict
from backend.app.modules.m08_skill_verification.schemas import SkillVerificationResult
from backend.app.modules.m08_skill_verification.service import AMVEService
from backend.app.modules.m09_skill_generalization.caching.generalized_plan_cache import (
    GeneralizedPlanCache,
)
from backend.app.modules.m09_skill_generalization.capabilities.capability_gap_analyzer import (
    analyze_capability_gaps,
    build_expansion_proposals,
)
from backend.app.modules.m09_skill_generalization.capabilities.capability_index import (
    CapabilityRegistry,
)
from backend.app.modules.m09_skill_generalization.config import (
    GeneralizationConfig,
    load_generalization_config,
)
from backend.app.modules.m09_skill_generalization.discovery.feature_dependency_graph import (
    build_feature_dependency_graph,
)
from backend.app.modules.m09_skill_generalization.discovery.feature_discovery_engine import (
    discover_required_features,
)
from backend.app.modules.m09_skill_generalization.enums import ExecutionMode
from backend.app.modules.m09_skill_generalization.execution.perception_pipeline_executor import (
    execute_perception_pipeline,
)
from backend.app.modules.m09_skill_generalization.planning.mathematical_strategy_generator import (
    generate_mathematical_strategy,
)
from backend.app.modules.m09_skill_generalization.planning.pipeline_generator import (
    generate_perception_pipeline,
)
from backend.app.modules.m09_skill_generalization.schemas import (
    ComputeBudget,
    ExecutionEnvironment,
    GeneralizedPlanBundle,
    LearningObjectiveInput,
)
from backend.app.modules.m09_skill_generalization.validation.pipeline_validator import (
    validate_generalized_bundle,
)

# Protected known skills stay on their existing Module 08 execution path by default.
_PROTECTED_EXISTING_SKILLS: frozenset[str] = frozenset({"drawing_circle", "handwriting_a"})


class SkillGeneralizationService:
    """Additive generalization engine delegating execution to the frozen Module 08 AMVEService."""

    def __init__(
        self,
        config: GeneralizationConfig | None = None,
        amve_service: AMVEService | None = None,
    ) -> None:
        """
        Input:
            config (GeneralizationConfig | None): Optional config override (defaults to env).
            amve_service (AMVEService | None): Existing M08 executor instance to reuse.

        Processing:
            1. Load config (defaulting to `DYNAMIC_SKILL_GENERALIZATION_ENABLED=false`).
            2. Initialize capability registry, versioned cache, and M08 AMVE executor.

        Output:
            None.

        Edge Cases Considered:
            - Zero cloud API clients instantiated; introduces zero background Gemma calls.
        """
        self.config = config or load_generalization_config()
        self.capability_registry = CapabilityRegistry()
        self.cache = GeneralizedPlanCache()
        self.amve = amve_service or AMVEService()

    def resolve_execution_mode(self, skill_id: str) -> ExecutionMode:
        """
        Input:
            skill_id (str): Incoming skill or template identifier.

        Processing:
            1. When feature flag is disabled, always return `ExecutionMode.EXISTING`.
            2. Protect known baseline skills (`handwriting_a`, `drawing_circle`) unless
               explicitly promoted via `VALIDATED_GENERALIZED`.

        Output:
            ExecutionMode: Resolved safe execution mode.

        Edge Cases Considered:
            - Guarantees zero silent migration of working handwriting or digital routes.
        """
        if not self.config.dynamic_skill_generalization_enabled:
            return ExecutionMode.EXISTING
        if (
            skill_id.strip().lower() in _PROTECTED_EXISTING_SKILLS
            and self.config.execution_mode != ExecutionMode.VALIDATED_GENERALIZED
        ):
            return ExecutionMode.EXISTING
        return self.config.execution_mode

    def prepare_plan(
        self,
        objective: LearningObjectiveInput,
        environment: ExecutionEnvironment | None = None,
        expected_state_version: int = 1,
        source_evidence_version: int = 1,
    ) -> GeneralizedPlanBundle:
        """
        Input:
            objective (LearningObjectiveInput): Unfamiliar or existing skill objective.
            environment (ExecutionEnvironment | None): Active sensors and calibration state.
            expected_state_version (int): Version for cache invalidation.
            source_evidence_version (int): Resource evidence version for cache invalidation.

        Processing:
            1. Return fresh cached bundle on hit.
            2. Discover required observable features & unobservable constraints.
            3. Build and validate typed feature dependency DAG.
            4. Analyze capability gaps and create offline `NOT_APPROVED` expansion proposals.
            5. Generate dynamic perception pipeline + M08 mathematical verification strategy.
            6. Validate bundle safety, budget, tool allowlist, and M08 loss DSL.
            7. Cache and return the validated bundle.

        Output:
            GeneralizedPlanBundle: Complete plan bundle with executability & limitations.

        Edge Cases Considered:
            - High-risk/safety-critical tasks are blocked from autonomous verification.
            - Unobservable/missing critical capabilities set `is_executable=False` honestly.
        """
        cached = self.cache.get(
            learner_id=objective.learner_id,
            skill_id=objective.skill_id,
            task_id=objective.task_id,
            step_id=objective.step_id,
            expected_state_version=expected_state_version,
            source_evidence_version=source_evidence_version,
            tool_registry_version=self.capability_registry.version,
        )
        if cached is not None:
            return cached

        env = environment or ExecutionEnvironment(
            available_modalities=objective.available_modalities,
            has_reference_calibration=objective.has_reference_calibration,
            max_latency_ms=self.config.max_pipeline_timeout_ms,
            allow_cloud_calls=False,
        )
        budget = ComputeBudget(
            max_operations=self.config.max_operations,
            max_latency_ms=min(env.max_latency_ms, self.config.max_pipeline_timeout_ms),
            max_image_side=self.config.max_image_side,
            allow_cloud_calls=False,
        )

        requirements = discover_required_features(objective)
        dep_graph = build_feature_dependency_graph(requirements)
        gap_report = analyze_capability_gaps(requirements, self.capability_registry, env)
        proposals = build_expansion_proposals(gap_report)
        perception_plan = generate_perception_pipeline(
            objective=objective,
            requirements=requirements,
            dep_graph=dep_graph,
            gap_report=gap_report,
            registry=self.capability_registry,
            environment=env,
            budget=budget,
        )
        verification_plan = generate_mathematical_strategy(objective, requirements, gap_report)

        errors = validate_generalized_bundle(
            dep_graph=dep_graph,
            gap_report=gap_report,
            perception_plan=perception_plan,
            verification_plan=verification_plan,
            cap_registry=self.capability_registry,
            math_registry=self.amve.registry,
        )
        if objective.is_safety_critical:
            errors.append(
                "Safety-critical tasks are not eligible for uncalibrated camera-only verification."
            )

        bundle = GeneralizedPlanBundle(
            skill_id=objective.skill_id,
            task_id=objective.task_id,
            step_id=objective.step_id,
            expected_state_version=expected_state_version,
            source_evidence_version=source_evidence_version,
            tool_registry_version=self.capability_registry.version,
            execution_mode=self.config.execution_mode,
            dependency_graph=dep_graph,
            gap_report=gap_report,
            expansion_proposals=proposals,
            perception_plan=perception_plan,
            verification_plan=verification_plan,
            is_executable=len(errors) == 0,
            validation_errors=errors,
            limitations=list(perception_plan.limitations),
        )
        self.cache.put(objective.learner_id, bundle)
        return bundle

    def execute_bundle_on_frame(
        self,
        bundle: GeneralizedPlanBundle,
        frame: np.ndarray,
        expected_features: dict[str, Any],
        session_id: str = "m09_generalized_session",
        source_generation: int = 1,
        action_in_progress: bool = False,
    ) -> dict[str, Any]:
        """
        Input:
            bundle (GeneralizedPlanBundle): Validated generalized plan bundle.
            frame (np.ndarray): RGB camera frame from existing capture pipeline.
            expected_features (dict[str, Any]): Source-grounded expected values.
            session_id (str): Active session identifier.
            source_generation (int): Active source generation ID.
            action_in_progress (bool): When True, return `IN_PROGRESS` without penalizing.

        Processing:
            1. Refuse execution cleanly when `bundle.is_executable` is False.
            2. Execute allowlisted CPU OpenCV perception pipeline.
            3. Delegate deterministic loss, constraint override, and localization to
               existing `AMVEService.execute_plan()`.
            4. Suppress duplicate feedback when running in `SHADOW_EVALUATION` mode.

        Output:
            dict[str, Any]:
                `frame_quality`, `observed_features`, `result` (`SkillVerificationResult`),
                `latency_ms`, and `shadow_suppressed`.

        Edge Cases Considered:
            - Never invents missing features or coordinates for unsupported bundles.
            - Zero cloud API calls during live execution.
        """
        t0 = time.perf_counter()
        if not bundle.is_executable:
            res = SkillVerificationResult(
                plan_id=bundle.verification_plan.plan_id,
                plan_version=bundle.verification_plan.version,
                session_id=session_id,
                task_id=bundle.task_id,
                step_id=bundle.step_id,
                expected_state_id=bundle.verification_plan.expected_state_id,
                verdict=SkillVerdict.UNSUPPORTED,
                verification_latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                limitations=bundle.validation_errors + bundle.limitations,
            )
            return {
                "frame_quality": {},
                "observed_features": {},
                "result": res,
                "latency_ms": res.verification_latency_ms,
                "shadow_suppressed": self.config.execution_mode == ExecutionMode.SHADOW_EVALUATION,
            }

        quality, observed = execute_perception_pipeline(frame, bundle.perception_plan)
        frame_id = f"m09_{int(time.time() * 1000)}"
        result = self.amve.execute_plan(
            session_id=session_id,
            plan=bundle.verification_plan,
            expected_features=expected_features,
            observed_features=observed,
            frame_id=frame_id,
            source_generation=source_generation,
            action_in_progress=action_in_progress,
        )
        shadow_suppressed = self.config.execution_mode == ExecutionMode.SHADOW_EVALUATION
        if shadow_suppressed:
            # Shadow evaluation MUST NOT emit duplicate speech or learner annotations.
            result.spoken_feedback = ""
            result.corrective_annotations = []
        return {
            "frame_quality": quality,
            "observed_features": observed,
            "result": result,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            "shadow_suppressed": shadow_suppressed,
        }
