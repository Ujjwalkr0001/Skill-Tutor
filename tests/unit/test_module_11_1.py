"""Unit and integration tests for Module 11.1 semantic ranking, acquisition, and readiness."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import (
    DiscoveryStatus,
    LearningGoal,
    ResourceAcquisitionMode,
    ResourceCandidate,
    ResourceDiscoveryResult,
    SearchResourceType,
)
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.curriculum.hierarchical_curriculum_planner import (
    group_lessons_hierarchically,
)
from backend.app.modules.m11_curriculum_planning.curriculum.readiness_evaluator import (
    evaluate_curriculum_readiness,
)
from backend.app.modules.m11_curriculum_planning.resources.resource_evaluator import (
    evaluate_resource_quality,
)
from backend.app.modules.m11_curriculum_planning.retrieval.curriculum_graphrag_adapter import (
    build_grounded_curriculum_context,
    chunk_acquired_content_to_knowledge_units,
)
from backend.app.modules.m11_curriculum_planning.schemas import (
    AcquisitionState,
    CurriculumCoverageReport,
    DiscoveredCompetency,
    LessonSpec,
)
from backend.app.modules.m11_curriculum_planning.service import CurriculumPlanningService


def test_semantic_ranker_fixes_conversational_french_regression() -> None:
    """
    Input:
        Reported Module 11 regression goal `Conversational French` paired with
        morphological/synonym variants and a commercial store page.

    Processing:
        1. Evaluate with `semantic_resource_ranking_enabled=True`.
        2. Verify `"French conversation practice for beginners"` is accepted (not rejected!).
        3. Verify paraphrase `"Learn to speak French in 5 minutes - dialogue"` is accepted.
        4. Verify commercial `/products/` page remains ineligible despite high relevance.

    Output:
        None (asserts semantic fix and mandatory gate precedence).

    Edge Cases Considered:
        - Morphological variants (`conversation` vs `conversational`) share root stem `convers`.
    """
    cfg = CurriculumPlanningConfig(semantic_resource_ranking_enabled=True)
    goal = LearningGoal(
        learner_id="L1",
        raw_goal="I want to learn conversational French",
        target_skill="conversational French",
    )
    c1 = ResourceCandidate(
        candidate_id="c1",
        title="Simple French Conversation Practice for Beginners",
        canonical_url="https://www.youtube.com/watch?v=fr1",
        provider="youtube",
        resource_type=SearchResourceType.VIDEO,
        discovery_query_id="q1",
    )
    c2 = ResourceCandidate(
        candidate_id="c2",
        title="Learn to speak French in 5 minutes - a dialogue for beginners",
        canonical_url="https://www.youtube.com/watch?v=fr2",
        provider="youtube",
        resource_type=SearchResourceType.VIDEO,
        discovery_query_id="q1",
    )
    c_paid = ResourceCandidate(
        candidate_id="c3",
        title="Conversational French Course Digital Download",
        canonical_url="https://shop.example.com/products/french-course",
        provider="tavily",
        resource_type=SearchResourceType.DOCUMENT,
        discovery_query_id="q1",
    )

    ev1 = evaluate_resource_quality(c1, goal, cfg)
    ev2 = evaluate_resource_quality(c2, goal, cfg)
    ev_paid = evaluate_resource_quality(c_paid, goal, cfg)

    assert ev1.eligible is True
    assert ev1.ranking_breakdown is not None
    assert ev1.relevance_score >= cfg.min_acceptable_relevance
    assert ev2.eligible is True
    assert ev_paid.eligible is False
    assert any("Commercial product" in r for r in ev_paid.mandatory_failure_reasons)


def test_metadata_only_cannot_establish_teaching_or_verification_ready() -> None:
    """
    Input:
        Eligible resource evaluation left in `METADATA_ONLY` state (no ingested bytes).

    Processing:
        1. Run `evaluate_curriculum_readiness()`.
        2. Verify `teaching_readiness_status` is `METADATA_ONLY` (never `TEACHING_READY`).
        3. Verify `verification_preparation_status` is `NOT_STARTED`.
        4. Confirm chunker refuses to create knowledge units from `METADATA_ONLY`.

    Output:
        None (asserts honest readiness gating).

    Edge Cases Considered:
        - Prevents search snippets from overstating curriculum readiness.
    """
    cfg = CurriculumPlanningConfig()
    goal = LearningGoal(learner_id="L1", raw_goal="Excel", target_skill="Excel")
    cand = ResourceCandidate(
        candidate_id="c1",
        title="Excel Accounting Basics",
        canonical_url="https://example.org/excel",
        provider="tavily",
        resource_type=SearchResourceType.WEB,
        discovery_query_id="q1",
    )
    ev = evaluate_resource_quality(cand, goal, cfg)
    ev.acquisition_state = AcquisitionState.METADATA_ONLY

    dims = evaluate_curriculum_readiness(
        evaluations=[ev],
        evidence_items=[],
        coverage=CurriculumCoverageReport(),
        modules=[],
        dag_errors=[],
    )
    assert dims["content_ingestion_status"] == "METADATA_ONLY"
    assert dims["teaching_readiness_status"] == "METADATA_ONLY"
    assert dims["verification_preparation_status"] == "NOT_STARTED"

    kus = chunk_acquired_content_to_knowledge_units(
        "c1", cand.canonical_url, "art_1", "Some text", AcquisitionState.METADATA_ONLY
    )
    assert kus == []
    ctx = build_grounded_curriculum_context(kus, neo4j_available=False)
    assert ctx.graph_retrieval_status == "DEGRADED_OFFLINE"


def test_hierarchical_grouping_narrow_vs_broad_goals() -> None:
    """
    Input:
        One narrow 2-competency graph and one broad 4-competency depth-2 graph.

    Processing:
        1. Call `group_lessons_hierarchically()` on both.
        2. Assert narrow goal produces 1 focused module.
        3. Assert broad goal produces multiple ordered phase modules.

    Output:
        None (asserts dynamic, non-hardcoded module hierarchy).

    Edge Cases Considered:
        - Never artificially pads narrow learning goals into multiple modules.
    """
    narrow_comps = [
        DiscoveredCompetency(competency_id="a", name="A", description="A"),
        DiscoveredCompetency(
            competency_id="b", name="B", description="B", prerequisite_ids=["a"]
        ),
    ]
    narrow_lessons = {
        c.competency_id: LessonSpec(
            lesson_id=f"l_{c.competency_id}",
            title=c.name,
            learning_objective=c.description,
            target_competency_ids=[c.competency_id],
        )
        for c in narrow_comps
    }
    narrow_mods = group_lessons_hierarchically(
        "narrow skill", narrow_comps, ["a", "b"], narrow_lessons
    )
    assert len(narrow_mods) == 1

    broad_comps = [
        DiscoveredCompetency(competency_id="c0", name="Basics", description="Basics"),
        DiscoveredCompetency(
            competency_id="c1", name="Core", description="Core", prerequisite_ids=["c0"]
        ),
        DiscoveredCompetency(
            competency_id="c2",
            name="Applied",
            description="Applied",
            difficulty_level="advanced",
            prerequisite_ids=["c1"],
        ),
        DiscoveredCompetency(
            competency_id="c3",
            name="Capstone",
            description="Capstone",
            difficulty_level="advanced",
            prerequisite_ids=["c2"],
        ),
    ]
    broad_lessons = {
        c.competency_id: LessonSpec(
            lesson_id=f"l_{c.competency_id}",
            title=c.name,
            learning_objective=c.description,
            target_competency_ids=[c.competency_id],
        )
        for c in broad_comps
    }
    broad_mods = group_lessons_hierarchically(
        "broad skill", broad_comps, ["c0", "c1", "c2", "c3"], broad_lessons
    )
    assert len(broad_mods) == 3
    assert [m.learning_phase for m in broad_mods] == [
        "foundations",
        "core_practice",
        "applied_mastery",
    ]


async def test_source_grounded_mode_uses_ingested_content_and_produces_knowledge_units() -> None:
    """
    Input:
        A discovery result containing one resource with pre-ingested content and one
        YouTube metadata-only video.

    Processing:
        1. Run `CurriculumPlanningService.build_curriculum_plan()` with M11.1 flags enabled.
        2. Verify acquired resource yields `artifact_id` + `knowledge_unit_ids`.
        3. Verify YouTube video stays cleanly in `metadata_only_resource_ids`.

    Output:
        None (asserts real provenance tracking through Module 11.1).

    Edge Cases Considered:
        - Never claims YouTube video bytes were downloaded automatically.
    """
    goal = LearningGoal(
        learner_id="L1",
        raw_goal="learn conversational French",
        target_skill="conversational French",
    )
    disc = ResourceDiscoveryResult(
        learning_goal=goal,
        acquisition_mode=ResourceAcquisitionMode.AUTONOMOUS_RESOURCE_DISCOVERY,
        discovered_candidates=[
            ResourceCandidate(
                candidate_id="c_doc",
                title="French Conversation Guide for Beginners",
                canonical_url="https://example.org/french-guide",
                provider="tavily",
                resource_type=SearchResourceType.WEB,
                description="Greetings, phrases, and practice exercises",
                discovery_query_id="q1",
                metadata={
                    "ingested_content": (
                        "Bonjour means hello. Practice greeting someone politely in French "
                        "every morning using clear vowel pronunciation and natural rhythm."
                    )
                },
            ),
            ResourceCandidate(
                candidate_id="c_yt",
                title="Simple French Conversation Practice",
                canonical_url="https://www.youtube.com/watch?v=xyz789",
                provider="youtube",
                resource_type=SearchResourceType.VIDEO,
                discovery_query_id="q1",
            ),
        ],
        discovery_status=DiscoveryStatus.COMPLETED,
    )
    svc = CurriculumPlanningService(
        config=CurriculumPlanningConfig(
            source_grounded_curriculum_enabled=True,
            semantic_resource_ranking_enabled=True,
            max_supplementary_rounds=0,
        )
    )
    plan = await svc.build_curriculum_plan(disc)
    assert "c_doc" in plan.acquired_resource_ids
    assert "c_yt" in plan.metadata_only_resource_ids
    assert len(plan.ingested_artifact_ids) == 1
    assert len(plan.knowledge_unit_ids) >= 1
    assert plan.content_ingestion_status == "CONTENT_INGESTED"
    assert plan.verification_preparation_status == "NOT_STARTED"
