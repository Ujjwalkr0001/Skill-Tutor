"""Builds personalized Module -> Lesson -> Practical Task -> Step plans from validated DAG."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import (
    LearningGoal,
    ResourceCandidate,
    SearchResourceType,
)
from backend.app.modules.m11_curriculum_planning.schemas import (
    CurriculumCoverageReport,
    CurriculumModuleSpec,
    DiscoveredCompetency,
    LessonSpec,
    PracticalStepSpec,
    PracticalTaskSpec,
)


def build_personalized_curriculum(
    goal: LearningGoal,
    competencies: list[DiscoveredCompetency],
    ordered_ids: list[str],
    eligible_candidates: list[ResourceCandidate],
    coverage: CurriculumCoverageReport,
) -> tuple[list[CurriculumModuleSpec], list[str]]:
    """
    Input:
        goal (LearningGoal): Structured learning goal and learner preferences.
        competencies (list[DiscoveredCompetency]): Consolidated competencies.
        ordered_ids (list[str]): Validated topological sequence of competency IDs.
        eligible_candidates (list[ResourceCandidate]): Filtered eligible source resources.
        coverage (CurriculumCoverageReport): Evidence coverage report.

    Processing:
        1. Group ordered competencies cleanly by difficulty tier into modules (never forces
           every skill into the same fixed lesson count).
        2. Generate lessons containing conceptual expected outcomes only (no numerical loss
           functions or reference extraction — deferred to Modules 12/13).
        3. Apply strict mastery personalization:
           - Skip only when `competency_id` is in `goal.verified_mastery_ids`.
           - Flag `needs_diagnostic_check=True` when self-reported familiarity exists.
        4. Size estimated effort sensibly against `goal.available_minutes_per_day`.

    Output:
        tuple[list[CurriculumModuleSpec], list[str]]: `(modules, personalization_decisions)`.

    Edge Cases Considered:
        - Unknown mastery never skips lessons.
        - Missing demonstrations/assessments are surfaced honestly as lesson limitations.
    """
    comp_map = {c.competency_id: c for c in competencies}
    cand_map = {c.candidate_id: c for c in eligible_candidates}
    verified = set(goal.verified_mastery_ids)
    self_reported = {x.lower() for x in goal.current_knowledge}
    daily_min = goal.available_minutes_per_day or 30
    decisions: list[str] = []

    if goal.verified_mastery_ids:
        decisions.append(
            f"Verified mastery honored for {len(goal.verified_mastery_ids)} competency ID(s)."
        )
    else:
        decisions.append(
            "No verified mastery on file; full foundational path scheduled with diagnostics."
        )
    if goal.available_minutes_per_day:
        decisions.append(f"Lesson effort paced around {daily_min} min/day learner target.")

    seq = ordered_ids or [c.competency_id for c in competencies]
    tiers: dict[str, list[DiscoveredCompetency]] = {}
    for cid in seq:
        comp = comp_map.get(cid)
        if comp is None:
            continue
        tiers.setdefault(comp.difficulty_level.lower() or "beginner", []).append(comp)

    modules: list[CurriculumModuleSpec] = []
    for m_idx, (tier_name, tier_comps) in enumerate(tiers.items(), start=1):
        lessons: list[LessonSpec] = []
        for l_idx, comp in enumerate(tier_comps, start=1):
            is_mastered = comp.competency_id in verified
            is_familiar = any(
                comp.name.lower() in s or s in comp.name.lower() for s in self_reported
            )
            if is_mastered:
                decisions.append(f"Skipped '{comp.name}' (verified mastery).")
            elif is_familiar:
                decisions.append(
                    f"Added diagnostic check for '{comp.name}' (self-reported only, not verified)."
                )

            demo_ids = [
                sid
                for sid in comp.source_candidate_ids
                if sid in cand_map and cand_map[sid].resource_type == SearchResourceType.VIDEO
            ]
            lims: list[str] = []
            if comp.competency_id in coverage.missing_demonstrations:
                lims.append("Practical demonstration evidence missing; add reference before M13.")
            if comp.competency_id in coverage.missing_assessments:
                lims.append("Assessment evidence missing; conceptual teaching ready only.")

            task = PracticalTaskSpec(
                task_id=f"task_{m_idx}_{l_idx}",
                title=f"Practice: {comp.name}",
                objective=f"Demonstrate observable proficiency in {comp.name}.",
                instructions=[
                    f"Review source material for {comp.name}.",
                    f"Attempt the guided {comp.name} exercise step by step.",
                ],
                required_concepts=list(comp.supporting_concepts) or [comp.name],
                required_tools=list(comp.required_tools),
                steps=[
                    PracticalStepSpec(
                        step_id=f"S{m_idx}_{l_idx}_1",
                        instruction=f"Prepare materials and perform core {comp.name} action.",
                        expected_outcome_description=(
                            f"Visible outcome aligns with foundational {comp.name} criteria."
                        ),
                        common_mistakes=list(comp.common_mistakes),
                    )
                ],
                expected_outcome_description=(
                    f"Conceptual outcome: learner produces a valid {comp.name} result."
                ),
                common_mistakes=list(comp.common_mistakes),
                assessment_requirements=[f"Verify {comp.name} against M12/M13 reference plan."],
                potential_evidence_requirements=(
                    ["practical_demonstration", "assessment_example"] if lims else []
                ),
            )
            lessons.append(
                LessonSpec(
                    lesson_id=f"les_{m_idx}_{l_idx}",
                    title=comp.name,
                    learning_objective=comp.description,
                    target_competency_ids=[comp.competency_id],
                    prerequisite_concept_ids=list(comp.prerequisite_ids),
                    source_candidate_ids=list(comp.source_candidate_ids),
                    demonstration_candidate_ids=demo_ids,
                    practical_tasks=[task],
                    common_mistakes=list(comp.common_mistakes),
                    assessment_objectives=[f"Confirm observable mastery of {comp.name}."],
                    estimated_minutes=max(10, min(daily_min, 30)),
                    required_tools=list(comp.required_tools),
                    skipped_due_to_verified_mastery=is_mastered,
                    needs_diagnostic_check=is_familiar and not is_mastered,
                    limitations=lims,
                )
            )
        modules.append(
            CurriculumModuleSpec(
                module_id=f"mod_{m_idx}",
                title=f"{goal.target_skill.title()} — {tier_name.title()} Foundations",
                objective=f"Build {tier_name}-level competencies for {goal.target_skill}.",
                lessons=lessons,
            )
        )
    return modules, decisions
