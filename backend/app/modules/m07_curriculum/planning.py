"""Prerequisite sequencing, priority scoring, adaptive pace, and remediation planning."""

from __future__ import annotations

import uuid

import networkx as nx

from backend.app.modules.m02_learner_profile.enums import ConnectivityPreference, SpeakingPace
from backend.app.modules.m07_curriculum.config import CurriculumConfig
from backend.app.modules.m07_curriculum.enums import (
    AssistanceLevel,
    CompetencyCategory,
    MasteryState,
    PaceAction,
)
from backend.app.modules.m07_curriculum.schemas import (
    Competency,
    LearningPaceContext,
    PaceDecision,
    RemediationPlan,
)

_PACE_ORDER = [SpeakingPace.SLOW, SpeakingPace.NORMAL, SpeakingPace.FAST]
_ASSIST_ORDER = [
    AssistanceLevel.DEMONSTRATION,
    AssistanceLevel.STEP_BY_STEP_GUIDANCE,
    AssistanceLevel.HINTS_ONLY,
    AssistanceLevel.INDEPENDENT,
]


def compute_competency_priority(competency: Competency) -> float:
    """
    Input:
        competency (Competency):
            Extracted competency whose relative instructional priority is computed.

    Processing:
        1. Assign base weight by category (SAFETY highest, then CONCEPTUAL,
           PROCEDURAL, PRACTICAL).
        2. Add small bonuses for verified source evidence and NEEDS_REVIEW mastery.
        3. Penalize already-MASTERED competencies so new work surfaces first.

    Output:
        float:
            Deterministic priority score rounded to 3 decimal places.

    Edge Cases Considered:
        - Explicit heuristic; no fabricated statistical claims.
    """
    base_weights = {
        CompetencyCategory.SAFETY: 100.0,
        CompetencyCategory.CONCEPTUAL: 80.0,
        CompetencyCategory.PROCEDURAL: 70.0,
        CompetencyCategory.PRACTICAL: 60.0,
    }
    score = base_weights.get(competency.category, 50.0)
    if competency.source_evidence_ids:
        score += 10.0
    if competency.mastery_state == MasteryState.NEEDS_REVIEW:
        score += 15.0
    elif competency.mastery_state == MasteryState.MASTERED:
        score -= 40.0
    return round(score, 3)


def sequence_competencies(
    competencies: list[Competency],
) -> tuple[list[Competency], list[str]]:
    """
    Input:
        competencies (list[Competency]):
            Unordered competencies with optional prerequisite competency IDs.

    Processing:
        1. Compute deterministic priority score for each competency.
        2. Construct a NetworkX DiGraph (`prerequisite -> dependent`).
        3. Perform lexicographical topological sort using negative priority as tie-breaker
           when acyclic; otherwise fall back to priority-sorted order and record warning.

    Output:
        tuple[list[Competency], list[str]]:
            `(ordered_competencies, warnings)`.

    Edge Cases Considered:
        - Handles cycles gracefully without crashing and emits an explicit warning.
        - Ignores dangling prerequisite IDs not present in `competencies`.
    """
    warnings: list[str] = []
    if not competencies:
        return [], warnings

    by_id: dict[str, Competency] = {}
    for comp in competencies:
        comp.priority_score = compute_competency_priority(comp)
        by_id[comp.competency_id] = comp

    graph = nx.DiGraph()
    for cid in by_id:
        graph.add_node(cid)
    for comp in competencies:
        for prereq_id in comp.prerequisite_competency_ids:
            if prereq_id in by_id:
                graph.add_edge(prereq_id, comp.competency_id)

    try:
        ordered_ids = list(
            nx.lexicographical_topological_sort(
                graph,
                key=lambda cid: (-by_id[cid].priority_score, cid),
            )
        )
    except nx.NetworkXUnfeasible:
        warnings.append(
            "Prerequisite cycle detected during sequencing; fell back to priority ordering."
        )
        ordered_ids = sorted(
            by_id.keys(),
            key=lambda cid: (-by_id[cid].priority_score, cid),
        )

    return [by_id[cid] for cid in ordered_ids], warnings


def _shift_speaking_pace(current: SpeakingPace, delta: int) -> SpeakingPace:
    """
    Input:
        current (SpeakingPace):
            Current speaking pace enum value.
        delta (int):
            Step offset (-1 slower, +1 faster).

    Processing:
        1. Shift index inside `_PACE_ORDER` clamped to valid bounds.

    Output:
        SpeakingPace:
            Adjusted speaking pace.

    Edge Cases Considered:
        - Clamps at SLOW and FAST without raising IndexError.
    """
    idx = _PACE_ORDER.index(current)
    return _PACE_ORDER[max(0, min(len(_PACE_ORDER) - 1, idx + delta))]


def _shift_assistance(current: AssistanceLevel, delta: int) -> AssistanceLevel:
    """
    Input:
        current (AssistanceLevel):
            Current scaffolding assistance level.
        delta (int):
            Step offset (-1 more support, +1 more independent).

    Processing:
        1. Shift index inside `_ASSIST_ORDER` clamped to valid bounds.

    Output:
        AssistanceLevel:
            Adjusted assistance level.

    Edge Cases Considered:
        - Clamps at DEMONSTRATION and INDEPENDENT.
    """
    idx = _ASSIST_ORDER.index(current)
    return _ASSIST_ORDER[max(0, min(len(_ASSIST_ORDER) - 1, idx + delta))]


def evaluate_adaptive_pace(
    pace_context: LearningPaceContext,
    config: CurriculumConfig | None = None,
) -> PaceDecision:
    """
    Input:
        pace_context (LearningPaceContext):
            Learner pace signals including duration ratio, mistakes, and explicit requests.
        config (CurriculumConfig | None):
            Optional threshold configuration.

    Processing:
        1. Compute duration ratio (`actual_duration_minutes / expected_duration_minutes`).
        2. Prioritize explicit learner slow/fast requests.
        3. Trigger `REMEDIATE` if `mistake_count >= config.struggle_mistake_threshold`.
        4. Trigger `SLOW_DOWN` if duration ratio exceeds `slow_completion_ratio`.
        5. Fade assistance (`ACCELERATE`) only when verified mastery confidence meets
           `mastery_fading_confidence_threshold` and mistakes are zero.
        6. Respect `LOW_BANDWIDTH` connectivity by favoring concise lessons.

    Output:
        PaceDecision:
            Explainable action, recommended speaking pace, assistance level, and duration.

    Edge Cases Considered:
        - Never skips fundamentals or increases independence solely on speed if mistakes occur.
    """
    cfg = config or CurriculumConfig()
    rationale: list[str] = []
    ratio = pace_context.actual_duration_minutes / pace_context.expected_duration_minutes
    lesson_mins = cfg.default_lesson_minutes

    if pace_context.connectivity_preference == ConnectivityPreference.LOW_BANDWIDTH:
        lesson_mins = max(5, lesson_mins - 5)
        rationale.append("Low-bandwidth preference applied: shortened lesson segment.")

    if pace_context.mistake_count >= cfg.struggle_mistake_threshold:
        rationale.append(
            f"Repeated mistakes ({pace_context.mistake_count}) met struggle threshold; "
            "inserting targeted remediation and increasing scaffolding."
        )
        return PaceDecision(
            action=PaceAction.REMEDIATE,
            recommended_speaking_pace=SpeakingPace.SLOW,
            recommended_assistance_level=_shift_assistance(
                pace_context.current_assistance_level, -1
            ),
            recommended_lesson_minutes=lesson_mins,
            insert_remediation=True,
            rationale=rationale,
        )

    if pace_context.requested_slower or ratio >= cfg.slow_completion_ratio:
        rationale.append("Learner requested slower pace or took longer than expected.")
        return PaceDecision(
            action=PaceAction.SLOW_DOWN,
            recommended_speaking_pace=_shift_speaking_pace(
                pace_context.current_speaking_pace, -1
            ),
            recommended_assistance_level=_shift_assistance(
                pace_context.current_assistance_level, -1
            ),
            recommended_lesson_minutes=lesson_mins,
            insert_remediation=False,
            rationale=rationale,
        )

    confident_fast = (
        pace_context.mistake_count == 0
        and pace_context.mastery_confidence is not None
        and pace_context.mastery_confidence >= cfg.mastery_fading_confidence_threshold
        and (pace_context.requested_faster or ratio <= cfg.fast_completion_ratio)
    )
    if confident_fast:
        rationale.append(
            "Zero mistakes and verified mastery confidence allow fading assistance."
        )
        return PaceDecision(
            action=PaceAction.ACCELERATE,
            recommended_speaking_pace=_shift_speaking_pace(
                pace_context.current_speaking_pace, 1
            ),
            recommended_assistance_level=_shift_assistance(
                pace_context.current_assistance_level, 1
            ),
            recommended_lesson_minutes=lesson_mins,
            insert_remediation=False,
            rationale=rationale,
        )

    rationale.append("Maintaining current pace and scaffolding level.")
    return PaceDecision(
        action=PaceAction.MAINTAIN,
        recommended_speaking_pace=pace_context.current_speaking_pace,
        recommended_assistance_level=pace_context.current_assistance_level,
        recommended_lesson_minutes=lesson_mins,
        insert_remediation=False,
        rationale=rationale,
    )


def build_remediation_plan(
    goal_id: uuid.UUID,
    target_step_id: str | None,
    missing_prerequisite_node_ids: list[str],
    recommended_review_lesson_ids: list[str],
) -> RemediationPlan:
    """
    Input:
        goal_id (uuid.UUID):
            Learning goal identifier.
        target_step_id (str | None):
            Optional practical step where repeated struggle occurred.
        missing_prerequisite_node_ids (list[str]):
            Prerequisite graph nodes to revisit.
        recommended_review_lesson_ids (list[str]):
            Existing lessons recommended for targeted review.

    Processing:
        1. Assemble a structured `RemediationPlan` with `DEMONSTRATION` support level.

    Output:
        RemediationPlan:
            Actionable remediation plan referencing prerequisite gaps and review lessons.

    Edge Cases Considered:
        - Works even when `target_step_id` or `recommended_review_lesson_ids` is empty.
    """
    return RemediationPlan(
        remediation_id=f"rem_{uuid.uuid4().hex[:12]}",
        goal_id=goal_id,
        target_step_id=target_step_id,
        missing_prerequisite_node_ids=list(missing_prerequisite_node_ids),
        recommended_review_lesson_ids=list(recommended_review_lesson_ids),
        assistance_level=AssistanceLevel.DEMONSTRATION,
        rationale="Targeted review assigned to reinforce prerequisites before retrying task.",
    )
