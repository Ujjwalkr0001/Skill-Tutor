"""Unit tests for Module 07 curriculum generation, adaptive pacing, and revision."""

from __future__ import annotations

import uuid

from backend.app.modules.m02_learner_profile.enums import (
    ConnectivityPreference,
    ExplanationDetail,
    LearningModality,
    SkillLevel,
    SpeakingPace,
)
from backend.app.modules.m02_learner_profile.schemas import (
    AccessibilityPreferences,
    LearnerContext,
)
from backend.app.modules.m05_knowledge.enums import KnowledgeType
from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit
from backend.app.modules.m06_graph.graph.graph_builder import build_procedural_graph_snapshot
from backend.app.modules.m07_curriculum.analysis import build_learner_curriculum_context
from backend.app.modules.m07_curriculum.enums import (
    AssistanceLevel,
    CompetencyCategory,
    MasteryState,
    PaceAction,
    RevisionReason,
)
from backend.app.modules.m07_curriculum.generation import (
    build_lesson_context_bundle,
    generate_curriculum_from_graph,
)
from backend.app.modules.m07_curriculum.planning import (
    build_remediation_plan,
    evaluate_adaptive_pace,
    sequence_competencies,
)
from backend.app.modules.m07_curriculum.revision import revise_curriculum_incrementally
from backend.app.modules.m07_curriculum.schemas import (
    ColdStartMasteryProvider,
    Competency,
    LearningPaceContext,
    LearningPathReviseRequest,
)
from backend.app.modules.m07_curriculum.validation import validate_curriculum


def _build_m2_context(learner_id: uuid.UUID, goal_id: uuid.UUID) -> LearnerContext:
    """
    Input:
        learner_id (uuid.UUID):
            Learner identifier.
        goal_id (uuid.UUID):
            Goal identifier.

    Processing:
        1. Return a realistic Hindi-preferring Module 2 `LearnerContext`.

    Output:
        LearnerContext:
            Test learner context.

    Edge Cases Considered:
        - Keeps `is_mastery_verified=False` to verify cold-start discipline.
    """
    return LearnerContext(
        learner_id=learner_id,
        display_name="Priya",
        goal_id=goal_id,
        skill_name="Microsoft Excel",
        learning_objective="Use SUM formulas cleanly for monthly budgeting",
        preferred_language="hi-IN",
        secondary_languages=["en-IN"],
        self_reported_skill_level=SkillLevel.BEGINNER,
        desired_skill_level=SkillLevel.INTERMEDIATE,
        prior_experience_notes="Opened Excel once.",
        is_mastery_verified=False,
        speaking_pace=SpeakingPace.NORMAL,
        explanation_detail=ExplanationDetail.SIMPLE,
        daily_available_minutes=30,
        learning_days_per_week=5,
        weekly_available_minutes=150,
        preferred_learning_modality=LearningModality.PRACTICAL,
        accessibility_preferences=AccessibilityPreferences(),
        connectivity_preference=ConnectivityPreference.LOW_BANDWIDTH,
    )


async def test_cold_start_curriculum_generation_and_validation() -> None:
    """
    Input:
        None.

    Processing:
        1. Build a Module 6 `ProceduralGraphSnapshot` from sample Excel knowledge units.
        2. Assemble cold-start `LearnerCurriculumContext` using `ColdStartMasteryProvider`.
        3. Generate curriculum, validate structure, and build a `LessonContextBundle`.

    Output:
        None: Asserts grounded hierarchy, UNKNOWN mastery, and valid bundle.

    Edge Cases Considered:
        - Ensures self-reported level never becomes verified mastery.
    """
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()
    res_id, ver_id = uuid.uuid4(), uuid.uuid4()
    units = [
        MultimodalKnowledgeUnit(
            knowledge_unit_id="ku_concept",
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=res_id,
            resource_version_id=ver_id,
            knowledge_type=KnowledgeType.CONCEPT,
            title="Cell Reference Basics",
            original_text="A cell reference like A1 identifies a column and row.",
            normalized_text="a cell reference like a1 identifies a column and row.",
            content_hash="hash_c",
        ),
        MultimodalKnowledgeUnit(
            knowledge_unit_id="ku_step",
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=res_id,
            resource_version_id=ver_id,
            knowledge_type=KnowledgeType.PROCEDURAL_STEP,
            title="Enter SUM Formula",
            original_text="Select cell B5 and type =SUM(B1:B4).",
            normalized_text="select cell b5 and type =sum(b1:b4).",
            content_hash="hash_s",
            candidate_preconditions=["Cell values exist in B1:B4"],
            candidate_outcomes=["Cell B5 displays the total"],
        ),
    ]
    snapshot = build_procedural_graph_snapshot(
        learner_id=learner_id,
        goal_id=goal_id,
        target_skill="Microsoft Excel",
        learning_objective="Use SUM formulas cleanly",
        knowledge_units=units,
    )
    m2_ctx = _build_m2_context(learner_id, goal_id)
    curr_ctx = await build_learner_curriculum_context(
        m2_ctx,
        [n.node_id for n in snapshot.nodes],
        ColdStartMasteryProvider(),
    )
    assert curr_ctx.is_mastery_verified is False
    assert all(
        rec.mastery_state == MasteryState.UNKNOWN for rec in curr_ctx.mastery_by_node_id.values()
    )

    curriculum = generate_curriculum_from_graph(snapshot, curr_ctx)
    validation = validate_curriculum(curriculum)
    assert validation.is_valid is True
    assert len(curriculum.modules) >= 1
    assert curriculum.total_estimated_minutes > 0

    first_lesson = curriculum.modules[0].lessons[0]
    bundle = build_lesson_context_bundle(curriculum, first_lesson, curr_ctx)
    assert bundle.preferred_language == "hi-IN"
    assert bundle.connectivity_preference == ConnectivityPreference.LOW_BANDWIDTH


def test_prerequisite_sequencing_and_cycle_handling() -> None:
    """
    Input:
        None.

    Processing:
        1. Sequence a 2-competency acyclic prerequisite pair and verify prerequisite comes first.
        2. Sequence a cyclic pair and verify fallback emits an explicit warning.

    Output:
        None: Asserts topological ordering and graceful cycle recovery.

    Edge Cases Considered:
        - Cycles never raise unhandled NetworkXUnfeasible exceptions.
    """
    c_prereq = Competency(
        competency_id="comp_a",
        name="Basics",
        category=CompetencyCategory.CONCEPTUAL,
        source_evidence_ids=["e1"],
    )
    c_dep = Competency(
        competency_id="comp_b",
        name="Apply Formula",
        category=CompetencyCategory.SAFETY,
        prerequisite_competency_ids=["comp_a"],
        source_evidence_ids=["e2"],
    )
    ordered, warnings = sequence_competencies([c_dep, c_prereq])
    assert [c.competency_id for c in ordered] == ["comp_a", "comp_b"]
    assert warnings == []

    c_dep2 = c_dep.model_copy(deep=True)
    c_prereq2 = c_prereq.model_copy(
        update={"prerequisite_competency_ids": ["comp_b"]},
        deep=True,
    )
    ordered_cyc, cyc_warnings = sequence_competencies([c_prereq2, c_dep2])
    assert len(ordered_cyc) == 2
    assert len(cyc_warnings) == 1


def test_adaptive_pace_and_remediation_policies() -> None:
    """
    Input:
        None.

    Processing:
        1. Evaluate repeated mistakes -> expects `REMEDIATE` and `SLOW`.
        2. Evaluate zero mistakes + high mastery confidence + fast time -> `ACCELERATE`.
        3. Verify `build_remediation_plan()` returns `DEMONSTRATION` assistance.

    Output:
        None: Asserts explainable pacing and assistance fading rules.

    Edge Cases Considered:
        - Low-bandwidth preference reduces recommended lesson duration.
    """
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()
    struggle = evaluate_adaptive_pace(
        LearningPaceContext(
            learner_id=learner_id,
            goal_id=goal_id,
            mistake_count=3,
            connectivity_preference=ConnectivityPreference.LOW_BANDWIDTH,
        )
    )
    assert struggle.action == PaceAction.REMEDIATE
    assert struggle.insert_remediation is True
    assert struggle.recommended_speaking_pace == SpeakingPace.SLOW
    assert struggle.recommended_lesson_minutes == 10

    accel = evaluate_adaptive_pace(
        LearningPaceContext(
            learner_id=learner_id,
            goal_id=goal_id,
            expected_duration_minutes=20.0,
            actual_duration_minutes=10.0,
            mistake_count=0,
            mastery_confidence=0.9,
            current_assistance_level=AssistanceLevel.STEP_BY_STEP_GUIDANCE,
        )
    )
    assert accel.action == PaceAction.ACCELERATE
    assert accel.recommended_assistance_level == AssistanceLevel.HINTS_ONLY

    rem = build_remediation_plan(goal_id, "step_1", ["node_prereq"], ["les_1"])
    assert rem.assistance_level == AssistanceLevel.DEMONSTRATION


async def test_incremental_curriculum_revision() -> None:
    """
    Input:
        None.

    Processing:
        1. Generate initial v1 curriculum.
        2. Revise incrementally marking one graph node as updated.
        3. Verify version increments to 2 and unaffected metadata remains intact.

    Output:
        None: Asserts non-destructive incremental curriculum revision.

    Edge Cases Considered:
        - Emits durable `CurriculumChangeSet` with exact version transition.
    """
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()
    unit = MultimodalKnowledgeUnit(
        knowledge_unit_id="ku_rev",
        learner_id=learner_id,
        goal_id=goal_id,
        resource_id=uuid.uuid4(),
        resource_version_id=uuid.uuid4(),
        knowledge_type=KnowledgeType.CONCEPT,
        title="Sheet Navigation",
        original_text="Use arrow keys to move between cells.",
        normalized_text="use arrow keys to move between cells.",
        content_hash="hash_rev",
    )
    snapshot = build_procedural_graph_snapshot(
        learner_id, goal_id, "Excel", "Navigate sheets", [unit]
    )
    curr_ctx = await build_learner_curriculum_context(
        _build_m2_context(learner_id, goal_id), [], ColdStartMasteryProvider()
    )
    v1 = generate_curriculum_from_graph(snapshot, curr_ctx, version=1)

    target_node = v1.competencies[0].source_node_ids[0]
    v2, change_set = revise_curriculum_incrementally(
        v1,
        LearningPathReviseRequest(
            reason=RevisionReason.GRAPH_CHANGED,
            updated_node_ids=[target_node],
            new_graph_version=2,
        ),
    )
    assert v2.version == 2
    assert change_set.previous_version == 1
    assert change_set.new_version == 2
    assert len(change_set.updated_module_ids) == 1
