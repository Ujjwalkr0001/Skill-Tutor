"""Goal/competency analysis, coverage analysis, and cold-start LearnerCurriculumContext."""

from __future__ import annotations

import uuid

from backend.app.modules.m02_learner_profile.schemas import LearnerContext
from backend.app.modules.m06_graph.enums import CoreNodeType, CoreRelationshipType
from backend.app.modules.m06_graph.schemas import ProceduralGraphSnapshot
from backend.app.modules.m07_curriculum.enums import (
    CompetencyCategory,
    CoverageLevel,
    MasteryState,
)
from backend.app.modules.m07_curriculum.schemas import (
    Competency,
    CoverageReport,
    LearnerCurriculumContext,
    MasteryEvidenceProvider,
)


def _node_type_to_category(node_type: CoreNodeType) -> CompetencyCategory:
    """
    Input:
        node_type (CoreNodeType):
            Module 6 core ontology node type.

    Processing:
        1. Map node type to an instructional CompetencyCategory.

    Output:
        CompetencyCategory:
            Instructional category label.

    Edge Cases Considered:
        - Maps safety constraints explicitly to `SAFETY`.
    """
    if node_type == CoreNodeType.SAFETY_CONSTRAINT:
        return CompetencyCategory.SAFETY
    if node_type in (CoreNodeType.PRACTICAL_TASK, CoreNodeType.PRACTICAL_STEP):
        return CompetencyCategory.PRACTICAL
    if node_type == CoreNodeType.PROCEDURE:
        return CompetencyCategory.PROCEDURAL
    return CompetencyCategory.CONCEPTUAL


def analyze_goal_competencies(
    snapshot: ProceduralGraphSnapshot,
    mastery_context: LearnerCurriculumContext,
) -> list[Competency]:
    """
    Input:
        snapshot (ProceduralGraphSnapshot):
            Source-grounded Module 6 procedural knowledge graph snapshot.
        mastery_context (LearnerCurriculumContext):
            Learner context containing optional verified mastery states (defaults to UNKNOWN).

    Processing:
        1. Select candidate competency nodes (Concepts, Procedures, PracticalTasks,
           PracticalSteps, and SafetyConstraints).
        2. Build competency prerequisite map from graph `REQUIRES` edges.
        3. Assess per-competency source coverage based on attached evidence IDs.
        4. Attach verified mastery state from `mastery_context` (never from self-report).

    Output:
        list[Competency]:
            Extracted competencies with prerequisites, evidence links, and coverage levels.

    Edge Cases Considered:
        - Returns empty list when graph contains no competency-bearing nodes.
        - Unknown mastery remains `MasteryState.UNKNOWN`.
    """
    target_types = {
        CoreNodeType.CONCEPT,
        CoreNodeType.PROCEDURE,
        CoreNodeType.PRACTICAL_TASK,
        CoreNodeType.PRACTICAL_STEP,
        CoreNodeType.SAFETY_CONSTRAINT,
    }
    eligible_nodes = [n for n in snapshot.nodes if n.node_type in target_types]
    node_to_comp_id = {n.node_id: f"comp_{n.node_id}" for n in eligible_nodes}

    prereqs_by_comp: dict[str, list[str]] = {cid: [] for cid in node_to_comp_id.values()}
    for edge in snapshot.edges:
        if edge.relationship_type != CoreRelationshipType.REQUIRES:
            continue
        src_cid = node_to_comp_id.get(edge.source_node_id)
        tgt_cid = node_to_comp_id.get(edge.target_node_id)
        if src_cid and tgt_cid and tgt_cid not in prereqs_by_comp[src_cid]:
            prereqs_by_comp[src_cid].append(tgt_cid)

    competencies: list[Competency] = []
    for node in eligible_nodes:
        cid = node_to_comp_id[node.node_id]
        has_evidence = len(node.source_evidence_ids) > 0
        coverage = CoverageLevel.SUFFICIENT if has_evidence else CoverageLevel.INSUFFICIENT
        mastery_rec = mastery_context.mastery_by_node_id.get(node.node_id)
        competencies.append(
            Competency(
                competency_id=cid,
                name=node.name,
                description=node.description,
                category=_node_type_to_category(node.node_type),
                source_node_ids=[node.node_id],
                prerequisite_competency_ids=prereqs_by_comp[cid],
                source_evidence_ids=list(node.source_evidence_ids),
                coverage_level=coverage,
                mastery_state=mastery_rec.mastery_state if mastery_rec else MasteryState.UNKNOWN,
            )
        )
    return competencies


def analyze_curriculum_coverage(
    goal_id: uuid.UUID,
    competencies: list[Competency],
    snapshot: ProceduralGraphSnapshot,
    curriculum_id: str | None = None,
) -> CoverageReport:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        competencies (list[Competency]):
            Extracted competencies for the goal.
        snapshot (ProceduralGraphSnapshot):
            Source Module 6 graph snapshot used to verify expected-state coverage.
        curriculum_id (str | None):
            Optional curriculum identifier once generated.

    Processing:
        1. Count sufficient, partial, and insufficient competencies.
        2. Identify any PracticalSteps missing a linked ExpectedState.
        3. Identify any prerequisite edges pointing to missing graph nodes.
        4. Determine overall coverage level conservatively.

    Output:
        CoverageReport:
            Structured report listing counts, missing expected states, and limitations.

    Edge Cases Considered:
        - Zero competencies yields `CoverageLevel.INSUFFICIENT`.
    """
    node_ids = {n.node_id for n in snapshot.nodes}
    missing_prereqs = sorted(
        {
            edge.target_node_id
            for edge in snapshot.edges
            if edge.relationship_type == CoreRelationshipType.REQUIRES
            and edge.target_node_id not in node_ids
        }
    )
    steps_with_state = {es.step_id for es in snapshot.expected_states}
    missing_expected_state = sorted(
        n.node_id
        for n in snapshot.nodes
        if n.node_type == CoreNodeType.PRACTICAL_STEP and n.node_id not in steps_with_state
    )

    suf = sum(1 for c in competencies if c.coverage_level == CoverageLevel.SUFFICIENT)
    par = sum(1 for c in competencies if c.coverage_level == CoverageLevel.PARTIAL)
    ins = sum(1 for c in competencies if c.coverage_level == CoverageLevel.INSUFFICIENT)

    if not competencies or ins == len(competencies):
        overall = CoverageLevel.INSUFFICIENT
    elif ins > 0 or par > 0 or missing_prereqs or missing_expected_state:
        overall = CoverageLevel.PARTIAL
    else:
        overall = CoverageLevel.SUFFICIENT

    unverified_gaps: list[str] = []
    if missing_expected_state:
        unverified_gaps.append(
            f"{len(missing_expected_state)} practical step(s) lack "
            "ExpectedState verification specs."
        )
    if missing_prereqs:
        unverified_gaps.append(
            f"{len(missing_prereqs)} prerequisite node(s) referenced but absent from graph."
        )

    return CoverageReport(
        curriculum_id=curriculum_id,
        goal_id=goal_id,
        total_competencies=len(competencies),
        sufficient_count=suf,
        partial_count=par,
        insufficient_count=ins,
        overall_coverage=overall,
        missing_prerequisite_node_ids=missing_prereqs,
        missing_expected_state_step_ids=missing_expected_state,
        unverified_gaps=unverified_gaps,
        limitations=list(snapshot.validation_warnings),
    )


async def build_learner_curriculum_context(
    learner_context: LearnerContext,
    node_ids: list[str],
    mastery_provider: MasteryEvidenceProvider,
) -> LearnerCurriculumContext:
    """
    Input:
        learner_context (LearnerContext):
            Module 2 learner profile, goal, language, and pacing preferences.
        node_ids (list[str]):
            Graph node IDs whose verified mastery states should be queried.
        mastery_provider (MasteryEvidenceProvider):
            Provider supplying verified mastery (cold-start returns UNKNOWN).

    Processing:
        1. Fetch verified mastery states via `mastery_provider`.
        2. Assemble `LearnerCurriculumContext` keeping `self_reported_skill_level`
           distinct from `is_mastery_verified`.

    Output:
        LearnerCurriculumContext:
            Typed personalization context consumed by Module 07 planning.

    Edge Cases Considered:
        - Cold-start learners always have `is_mastery_verified=False` and `UNKNOWN` mastery.
    """
    mastery_map = await mastery_provider.get_mastery_states(
        learner_context.learner_id,
        learner_context.goal_id,
        node_ids,
    )
    has_verified = any(rec.mastery_state != MasteryState.UNKNOWN for rec in mastery_map.values())
    return LearnerCurriculumContext(
        learner_id=learner_context.learner_id,
        goal_id=learner_context.goal_id,
        skill_name=learner_context.skill_name,
        learning_objective=learner_context.learning_objective,
        preferred_language=learner_context.preferred_language,
        secondary_languages=list(learner_context.secondary_languages),
        self_reported_skill_level=learner_context.self_reported_skill_level,
        desired_skill_level=learner_context.desired_skill_level,
        is_mastery_verified=has_verified,
        speaking_pace=learner_context.speaking_pace,
        explanation_detail=learner_context.explanation_detail,
        preferred_learning_modality=learner_context.preferred_learning_modality,
        daily_available_minutes=learner_context.daily_available_minutes,
        learning_days_per_week=learner_context.learning_days_per_week,
        connectivity_preference=learner_context.connectivity_preference,
        mastery_by_node_id=mastery_map,
    )
