"""Deterministic-first perception capability router and voice-question dependency router."""

from __future__ import annotations

from backend.app.modules.m07_9_perception.config import PerceptionConfig
from backend.app.modules.m07_9_perception.enums import (
    ExecutionPriority,
    FreshnessStatus,
    PerceptionCapability,
    QuestionDependency,
    SourceType,
)
from backend.app.modules.m07_9_perception.frames import is_camera_source
from backend.app.modules.m07_9_perception.schemas import (
    BoundingBox,
    PerceptionPlan,
    QuestionRoutingDecision,
)

_TEXT_OBJECTIVE_HINTS = (
    "tab",
    "menu",
    "formula",
    "cell",
    "code",
    "error",
    "text",
    "button",
    "book",
    "read",
    "label",
    "ribbon",
    "document",
    "slide",
)
_GEOMETRIC_OBJECTIVE_HINTS = (
    "stitch",
    "embroidery",
    "drawing",
    "sketch",
    "shape",
    "angle",
    "proportion",
    "hand",
    "alignment",
    "contour",
    "needle",
)
_VISUAL_QUESTION_HINTS = (
    "screen",
    "dikha",
    "dikh",
    "khula",
    "open",
    "menu",
    "tab",
    "button",
    "option",
    "this",
    "yeh",
    "ye",
    "here",
    "yahan",
    "formula",
    "error",
    "wrong",
    "galti",
    "check",
    "look",
    "dekho",
)
_FRESH_VISUAL_HINTS = (
    "why",
    "kyu",
    "error",
    "current",
    "abhi",
    "changed",
    "now",
    "formula",
    "giving",
)


class PerceptionRouter:
    """Builds typed `PerceptionPlan` objects deterministically without per-frame LLM calls."""

    def __init__(self, config: PerceptionConfig) -> None:
        """
        Input:
            config (PerceptionConfig):
                Default latency budgets and freshness windows.

        Processing:
            1. Store configuration reference.

        Output:
            None.

        Edge Cases Considered:
            - Works identically for unseen skills by inspecting required evidence cues.
        """
        self._config = config

    def build_plan(
        self,
        session_id: str,
        frame_id: str,
        source_type: SourceType,
        learning_objective: str = "",
        required_regions: list[BoundingBox] | None = None,
        has_meaningful_change: bool = True,
        learner_question_urgent: bool = False,
    ) -> PerceptionPlan:
        """
        Input:
            session_id (str):
                Active learner session ID.
            frame_id (str):
                Target frame identifier.
            source_type (SourceType):
                Capture device / source classification.
            learning_objective (str):
                Current lesson step or expected-state objective description.
            required_regions (list[BoundingBox] | None):
                Optional spatial regions needing prioritized inspection.
            has_meaningful_change (bool):
                Whether lightweight frame analysis detected a meaningful change.
            learner_question_urgent (bool):
                True when triggered by an active learner question needing visual evidence.

        Processing:
            1. Inspect objective cues (text/UI vs geometric/physical action).
            2. Combine with source type (camera vs screen) and change status.
            3. Emit minimal required capabilities so OCR is skipped whenever unneeded.

        Output:
            PerceptionPlan:
                Typed execution plan with explicit reason codes and latency budget.

        Edge Cases Considered:
            - Unchanged screen without urgent question emits empty OCR requirements.
            - Physical/vocational camera skills activate object/motion/spatial analysis
              instead of blind full-screen OCR.
        """
        obj_lower = learning_objective.lower()
        needs_text = any(tok in obj_lower for tok in _TEXT_OBJECTIVE_HINTS)
        needs_geom = any(tok in obj_lower for tok in _GEOMETRIC_OBJECTIVE_HINTS)
        camera = is_camera_source(source_type)

        required: list[PerceptionCapability] = []
        optional: list[PerceptionCapability] = []
        reason_codes: list[str] = []

        if not has_meaningful_change and not learner_question_urgent:
            return PerceptionPlan(
                session_id=session_id,
                frame_id=frame_id,
                source_type=source_type,
                learning_objective=learning_objective,
                required_capabilities=[],
                optional_capabilities=[PerceptionCapability.SCREEN_STATE_ANALYSIS],
                execution_priority=ExecutionPriority.LOW,
                maximum_latency_budget_ms=50.0,
                reason_codes=["UNCHANGED_FRAME_REUSE_CACHE"],
                expected_output_features=["cached_state"],
            )

        if camera:
            if needs_geom and not needs_text:
                required.extend(
                    [
                        PerceptionCapability.OBJECT_TRACKING,
                        PerceptionCapability.MOTION_ANALYSIS,
                        PerceptionCapability.SPATIAL_ANALYSIS,
                    ]
                )
                optional.append(PerceptionCapability.CONTOUR_EXTRACTION)
                reason_codes.append("CAMERA_GEOMETRIC_SKILL_SKIP_OCR")
            elif needs_text:
                required.extend(
                    [
                        PerceptionCapability.TEXT_DETECTION,
                        PerceptionCapability.TEXT_RECOGNITION,
                    ]
                )
                optional.append(PerceptionCapability.MULTIMODAL_REASONING)
                reason_codes.append("CAMERA_TEXT_REQUIRED_BY_OBJECTIVE")
            else:
                required.extend(
                    [
                        PerceptionCapability.MOTION_ANALYSIS,
                        PerceptionCapability.TEXT_DETECTION,
                    ]
                )
                optional.append(PerceptionCapability.MULTIMODAL_REASONING)
                reason_codes.append("CAMERA_DEFAULT_TEXT_PRESENCE_GATE")
        else:
            required.append(PerceptionCapability.SCREEN_STATE_ANALYSIS)
            if needs_text or not needs_geom:
                required.extend(
                    [
                        PerceptionCapability.TEXT_DETECTION,
                        PerceptionCapability.TEXT_RECOGNITION,
                    ]
                )
                reason_codes.append("SCREEN_INCREMENTAL_TEXT_REQUIRED")
            optional.append(PerceptionCapability.MULTIMODAL_REASONING)

        if learner_question_urgent:
            priority = ExecutionPriority.URGENT_LEARNER_QUESTION
            reason_codes.append("LEARNER_QUESTION_PRIORITY")
        else:
            priority = ExecutionPriority.NORMAL

        return PerceptionPlan(
            session_id=session_id,
            frame_id=frame_id,
            source_type=source_type,
            learning_objective=learning_objective,
            required_capabilities=required,
            optional_capabilities=optional,
            required_regions=required_regions or [],
            execution_priority=priority,
            maximum_latency_budget_ms=self._config.default_latency_budget_ms,
            freshness_requirements={"ocr_text_ms": self._config.observation_fresh_window_ms},
            reason_codes=reason_codes,
            expected_output_features=[c.value for c in required],
        )


class QuestionDependencyRouter:
    """Classifies whether a spoken learner question depends on fresh OCR evidence."""

    def classify(
        self,
        question_text: str,
        cached_freshness: FreshnessStatus = FreshnessStatus.UNAVAILABLE,
        has_visible_evidence: bool = False,
    ) -> QuestionRoutingDecision:
        """
        Input:
            question_text (str):
                Recognized learner utterance.
            cached_freshness (FreshnessStatus):
                Current freshness status of cached observation for this session.
            has_visible_evidence (bool):
                True when cached observation actually contains grounded visual data.

        Processing:
            1. Check if question references on-screen/camera state.
            2. If context-independent (e.g. "What is animation?"), return immediately
               with `must_wait_for_ocr=False`.
            3. If visually dependent, check whether fresh cached evidence suffices or
               fresh OCR/vision inference is needed.

        Output:
            QuestionRoutingDecision:
                Typed routing decision instructing the voice pipeline whether to answer
                immediately or trigger prioritized perception.

        Edge Cases Considered:
            - Empty questions return `INSUFFICIENT_EVIDENCE` safely.
            - Context-independent questions never block behind slow OCR jobs.
        """
        text = question_text.strip().lower()
        if not text:
            return QuestionRoutingDecision(
                dependency=QuestionDependency.INSUFFICIENT_EVIDENCE,
                must_wait_for_ocr=False,
                can_answer_immediately=False,
                reason_codes=["EMPTY_QUESTION"],
            )

        references_visual = any(tok in text for tok in _VISUAL_QUESTION_HINTS)
        if not references_visual:
            return QuestionRoutingDecision(
                dependency=QuestionDependency.CONTEXT_INDEPENDENT,
                must_wait_for_ocr=False,
                can_answer_immediately=True,
                reason_codes=["CONCEPTUAL_QUESTION_NO_OCR_NEEDED"],
            )

        demands_fresh = any(tok in text for tok in _FRESH_VISUAL_HINTS)
        cache_usable = has_visible_evidence and cached_freshness in (
            FreshnessStatus.FRESH,
            FreshnessStatus.CACHED_VERIFIED,
        )

        if cache_usable and not demands_fresh:
            return QuestionRoutingDecision(
                dependency=QuestionDependency.USES_FRESH_CACHE,
                must_wait_for_ocr=False,
                can_answer_immediately=True,
                reason_codes=["FRESH_CACHED_EVIDENCE_SUFFICIENT"],
            )

        return QuestionRoutingDecision(
            dependency=QuestionDependency.NEEDS_FRESH_EVIDENCE,
            must_wait_for_ocr=True,
            can_answer_immediately=False,
            required_capabilities=[
                PerceptionCapability.TEXT_DETECTION,
                PerceptionCapability.TEXT_RECOGNITION,
            ],
            reason_codes=["FRESH_VISUAL_EVIDENCE_REQUIRED"],
        )
