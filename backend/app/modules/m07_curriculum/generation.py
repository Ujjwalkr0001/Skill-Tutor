"""Source-grounded curriculum hierarchy and bounded LessonContextBundle generation."""

from __future__ import annotations

import uuid

from backend.app.modules.m02_learner_profile.enums import SkillLevel
from backend.app.modules.m06_graph.enums import CoreNodeType
from backend.app.modules.m06_graph.schemas import ProceduralGraphSnapshot
from backend.app.modules.m07_curriculum.analysis import (
    analyze_curriculum_coverage,
    analyze_goal_competencies,
)
from backend.app.modules.m07_curriculum.config import CurriculumConfig
from backend.app.modules.m07_curriculum.enums import (
    AssistanceLevel,
    CompetencyCategory,
    CurriculumStatus,
    DifficultyLevel,
    LessonType,
)
from backend.app.modules.m07_curriculum.planning import sequence_competencies
from backend.app.modules.m07_curriculum.schemas import (
    Competency,
    Curriculum,
    LearnerCurriculumContext,
    LearningModule,
    Lesson,
    LessonContextBundle,
    MasteryCheckpoint,
    PracticalStepReference,
    PracticalTask,
)


def _initial_assistance_for_context(context: LearnerCurriculumContext) -> AssistanceLevel:
    """
    Input:
        context (LearnerCurriculumContext):
            Learner profile context.

    Processing:
        1. Choose conservative starting scaffolding based on self-reported level
           while never skipping fundamentals when mastery is unverified.

    Output:
        AssistanceLevel:
            Initial scaffolding level for lessons and tasks.

    Edge Cases Considered:
        - `UNKNOWN` or `BEGINNER` defaults to `STEP_BY_STEP_GUIDANCE`.
    """
    if context.is_mastery_verified and context.self_reported_skill_level == SkillLevel.ADVANCED:
        return AssistanceLevel.HINTS_ONLY
    return AssistanceLevel.STEP_BY_STEP_GUIDANCE


def _difficulty_for_category(category: CompetencyCategory) -> DifficultyLevel:
    """
    Input:
        category (CompetencyCategory):
            Competency category.

    Processing:
        1. Map safety/conceptual competencies to FOUNDATIONAL and practical ones to BEGINNER.

    Output:
        DifficultyLevel:
            Difficulty label.

    Edge Cases Considered:
        - Keeps progression accessible for cold-start learners.
    """
    if category in (CompetencyCategory.SAFETY, CompetencyCategory.CONCEPTUAL):
        return DifficultyLevel.FOUNDATIONAL
    return DifficultyLevel.BEGINNER


def _build_step_references(
    snapshot: ProceduralGraphSnapshot,
    max_steps: int,
) -> list[PracticalStepReference]:
    """
    Input:
        snapshot (ProceduralGraphSnapshot):
            Source Module 6 graph snapshot with ExpectedStates, ActionSpecs, and Mistakes.
        max_steps (int):
            Maximum number of steps attached to one task.

    Processing:
        1. Index ExpectedStates, ActionSpecifications, and CommonMistakes by `step_id`.
        2. Convert each `PRACTICAL_STEP` node into a cross-modal `PracticalStepReference`.

    Output:
        list[PracticalStepReference]:
            Ordered step references linked to Module 6 verification contracts.

    Edge Cases Considered:
        - Explicitly marks `verification_available=False` when no ExpectedState exists.
    """
    es_by_step = {es.step_id: es for es in snapshot.expected_states}
    act_by_step = {act.step_id: act for act in snapshot.action_specifications}
    mistakes_by_step: dict[str, list[str]] = {}
    for m in snapshot.common_mistakes:
        for sid in m.related_step_ids:
            mistakes_by_step.setdefault(sid, []).append(m.mistake_id)

    step_nodes = [n for n in snapshot.nodes if n.node_type == CoreNodeType.PRACTICAL_STEP]
    refs: list[PracticalStepReference] = []
    for idx, node in enumerate(step_nodes[:max_steps], start=1):
        es = es_by_step.get(node.node_id)
        act = act_by_step.get(node.node_id)
        limitations = list(es.limitations) if es else ["No ExpectedState available for step."]
        refs.append(
            PracticalStepReference(
                step_id=node.node_id,
                step_order=idx,
                step_name=node.name,
                action_description=act.action_description if act else node.description,
                expected_state_id=es.expected_state_id if es else None,
                action_specification_id=act.action_specification_id if act else None,
                success_criterion_ids=list(es.success_criterion_ids) if es else [],
                common_mistake_ids=list(mistakes_by_step.get(node.node_id, [])),
                reference_evidence_ids=list(node.source_evidence_ids),
                verification_available=es is not None,
                limitations=limitations,
            )
        )
    return refs


def generate_curriculum_from_graph(
    snapshot: ProceduralGraphSnapshot,
    learner_context: LearnerCurriculumContext,
    config: CurriculumConfig | None = None,
    version: int = 1,
    include_optional_reviews: bool = True,
) -> Curriculum:
    """
    Input:
        snapshot (ProceduralGraphSnapshot):
            Source-grounded Module 6 procedural knowledge graph snapshot.
        learner_context (LearnerCurriculumContext):
            Structured learner preferences, language, and cold-start mastery context.
        config (CurriculumConfig | None):
            Optional generation parameters.
        version (int):
            Curriculum version number (1 for initial generation).
        include_optional_reviews (bool):
            Whether to attach an independent review checkpoint per module.

    Processing:
        1. Extract competencies and analyze source coverage.
        2. Topologically sequence competencies respecting hard prerequisites.
        3. Group sequenced competencies into `LearningModule`s bounded by
           `config.max_lessons_per_module`.
        4. Build `Lesson`s, `PracticalTask`s, cross-modal `PracticalStepReference`s,
           and `MasteryCheckpoint`s strictly grounded in graph nodes and evidence IDs.
        5. Compute total estimated learning minutes and return the `Curriculum`.

    Output:
        Curriculum:
            Validated, versioned, source-grounded personalized curriculum.

    Edge Cases Considered:
        - Preserves explicit limitations and coverage gaps rather than fabricating content.
        - Returns a valid empty-module curriculum with INSUFFICIENT coverage if graph is empty.
    """
    cfg = config or CurriculumConfig()
    curriculum_id = f"curr_{uuid.uuid4().hex[:12]}"
    assistance = _initial_assistance_for_context(learner_context)

    raw_competencies = analyze_goal_competencies(snapshot, learner_context)
    ordered_competencies, seq_warnings = sequence_competencies(raw_competencies)
    coverage = analyze_curriculum_coverage(
        goal_id=learner_context.goal_id,
        competencies=ordered_competencies,
        snapshot=snapshot,
        curriculum_id=curriculum_id,
    )

    step_refs = _build_step_references(snapshot, cfg.max_steps_per_task)
    modules: list[LearningModule] = []
    comp_to_module: dict[str, str] = {}

    chunk_size = cfg.max_lessons_per_module
    grouped: list[list[Competency]] = [
        ordered_competencies[i : i + chunk_size]
        for i in range(0, len(ordered_competencies), chunk_size)
    ]

    total_minutes = 0
    for mod_idx, group in enumerate(grouped, start=1):
        module_id = f"mod_{uuid.uuid4().hex[:12]}"
        for comp in group:
            comp_to_module[comp.competency_id] = module_id

        prereq_mods: list[str] = []
        lessons: list[Lesson] = []
        module_minutes = 0

        for les_idx, comp in enumerate(group, start=1):
            lesson_id = f"les_{uuid.uuid4().hex[:12]}"
            is_practical = comp.category in (
                CompetencyCategory.PRACTICAL,
                CompetencyCategory.PROCEDURAL,
            )
            lesson_type = (
                LessonType.GUIDED_PRACTICE if is_practical else LessonType.CONCEPT_EXPLANATION
            )
            lesson_minutes = min(
                cfg.default_lesson_minutes,
                max(5, learner_context.daily_available_minutes),
            )
            tasks: list[PracticalTask] = []
            if is_practical and step_refs:
                matching_steps = [
                    r for r in step_refs if r.step_id in comp.source_node_ids
                ] or step_refs[:1]
                tasks.append(
                    PracticalTask(
                        task_id=f"tsk_{uuid.uuid4().hex[:12]}",
                        lesson_id=lesson_id,
                        title=f"Practice: {comp.name}",
                        objective=f"Perform {comp.name} using source-grounded steps.",
                        difficulty=_difficulty_for_category(comp.category),
                        assistance_level=assistance,
                        estimated_minutes=max(5, lesson_minutes - 5),
                        steps=matching_steps,
                        source_evidence_ids=list(comp.source_evidence_ids),
                    )
                )

            lessons.append(
                Lesson(
                    lesson_id=lesson_id,
                    module_id=module_id,
                    sequence_order=les_idx,
                    title=comp.name,
                    objective=comp.description or f"Understand and apply {comp.name}.",
                    lesson_type=lesson_type,
                    difficulty=_difficulty_for_category(comp.category),
                    assistance_level=assistance,
                    estimated_minutes=lesson_minutes,
                    target_competency_ids=[comp.competency_id],
                    source_evidence_ids=list(comp.source_evidence_ids),
                    limitations=(
                        []
                        if comp.source_evidence_ids
                        else ["No direct source evidence ID linked to this competency."]
                    ),
                    tasks=tasks,
                )
            )
            module_minutes += lesson_minutes

            for prereq_cid in comp.prerequisite_competency_ids:
                pm_id = comp_to_module.get(prereq_cid)
                if pm_id and pm_id != module_id and pm_id not in prereq_mods:
                    prereq_mods.append(pm_id)

        checkpoint: MasteryCheckpoint | None = None
        if include_optional_reviews:
            target_step_ids = [r.step_id for r in step_refs if r.expected_state_id]
            crit_ids = [
                cid for r in step_refs for cid in r.success_criterion_ids
            ]
            checkpoint = MasteryCheckpoint(
                checkpoint_id=f"chk_{uuid.uuid4().hex[:12]}",
                module_id=module_id,
                title=f"Module {mod_idx} Mastery Checkpoint",
                target_step_ids=target_step_ids,
                required_success_criterion_ids=crit_ids,
            )

        modules.append(
            LearningModule(
                module_id=module_id,
                curriculum_id=curriculum_id,
                sequence_order=mod_idx,
                title=f"{learner_context.skill_name} — Module {mod_idx}",
                description=f"Source-grounded competencies for {learner_context.skill_name}.",
                difficulty=_difficulty_for_category(group[0].category),
                estimated_minutes=module_minutes,
                competency_ids=[c.competency_id for c in group],
                prerequisite_module_ids=prereq_mods,
                lessons=lessons,
                checkpoint=checkpoint,
            )
        )
        total_minutes += module_minutes

    limitations = list(snapshot.validation_warnings) + seq_warnings + coverage.unverified_gaps
    return Curriculum(
        curriculum_id=curriculum_id,
        learner_id=learner_context.learner_id,
        goal_id=learner_context.goal_id,
        title=f"Personalized {learner_context.skill_name} Curriculum",
        skill_name=learner_context.skill_name,
        version=version,
        status=CurriculumStatus.ACTIVE,
        source_graph_version=snapshot.graph_version,
        preferred_language=learner_context.preferred_language,
        total_estimated_minutes=total_minutes,
        competencies=ordered_competencies,
        modules=modules,
        coverage_report=coverage,
        limitations=limitations,
        processing_version=cfg.processing_version,
    )


def build_lesson_context_bundle(
    curriculum: Curriculum,
    lesson: Lesson,
    learner_context: LearnerCurriculumContext,
) -> LessonContextBundle:
    """
    Input:
        curriculum (Curriculum):
            Owning curriculum aggregate.
        lesson (Lesson):
            Target lesson requested by future Module 10/15 teachers.
        learner_context (LearnerCurriculumContext):
            Learner language, pace, explanation, and connectivity preferences.

    Processing:
        1. Extract only the bounded lesson metadata, tasks, prerequisites, and evidence IDs.

    Output:
        LessonContextBundle:
            Compact, source-grounded teaching context ready for live AI tutoring.

    Edge Cases Considered:
        - Never dumps the full curriculum or unrelated lessons into the bundle.
    """
    return LessonContextBundle(
        lesson_id=lesson.lesson_id,
        module_id=lesson.module_id,
        curriculum_id=curriculum.curriculum_id,
        learner_id=curriculum.learner_id,
        goal_id=curriculum.goal_id,
        lesson_title=lesson.title,
        lesson_objective=lesson.objective,
        preferred_language=learner_context.preferred_language,
        speaking_pace=learner_context.speaking_pace,
        explanation_detail=learner_context.explanation_detail,
        assistance_level=lesson.assistance_level,
        connectivity_preference=learner_context.connectivity_preference,
        tasks=list(lesson.tasks),
        prerequisite_lesson_ids=list(lesson.prerequisite_lesson_ids),
        source_evidence_ids=list(lesson.source_evidence_ids),
        limitations=list(lesson.limitations),
    )
