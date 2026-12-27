"""Unit tests for Module 11 evaluation, consolidation, coverage, and NetworkX DAG validation."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import (
    LearningGoal,
    ResourceCandidate,
    SearchResourceType,
)
from backend.app.modules.m11_curriculum_planning.competencies.competency_resolver import (
    consolidate_competencies,
)
from backend.app.modules.m11_curriculum_planning.config import CurriculumPlanningConfig
from backend.app.modules.m11_curriculum_planning.coverage.coverage_analyzer import (
    analyze_curriculum_coverage,
)
from backend.app.modules.m11_curriculum_planning.curriculum.prerequisite_validator import (
    validate_prerequisite_graph,
)
from backend.app.modules.m11_curriculum_planning.resources.evidence_classifier import (
    classify_instructional_evidence,
)
from backend.app.modules.m11_curriculum_planning.resources.resource_evaluator import (
    evaluate_resource_quality,
)
from backend.app.modules.m11_curriculum_planning.schemas import (
    CoverageStatus,
    DiscoveredCompetency,
)


def test_commercial_store_page_rejected_despite_relevance() -> None:
    """
    Input:
        A paid `/products/` embroidery PDF candidate and a free YouTube tutorial candidate.

    Processing:
        1. Evaluate both candidates against an embroidery learning goal.
        2. Confirm commercial product page fails mandatory eligibility gate.
        3. Confirm duplicate URL is flagged on second pass.

    Output:
        None (asserts mandatory failure gates are never masked by scores).

    Edge Cases Considered:
        - High topical overlap does not bypass commercial/duplicate gates.
    """
    goal = LearningGoal(
        learner_id="L1",
        raw_goal="learn embroidery",
        target_skill="embroidery",
        target_competencies=["running stitch"],
    )
    cfg = CurriculumPlanningConfig()
    seen: set[str] = set()

    paid = ResourceCandidate(
        candidate_id="c1",
        title="Beginner Embroidery PDF Digital Download",
        canonical_url="https://shop.example.com/products/embroidery-pdf",
        provider="tavily",
        resource_type=SearchResourceType.DOCUMENT,
        discovery_query_id="q1",
    )
    ev_paid = evaluate_resource_quality(paid, goal, cfg, seen)
    assert not ev_paid.eligible
    assert any("Commercial product" in r for r in ev_paid.mandatory_failure_reasons)

    free_vid = ResourceCandidate(
        candidate_id="c2",
        title="Beginner Embroidery Tutorial Step by Step",
        canonical_url="https://www.youtube.com/watch?v=abc123",
        provider="youtube",
        resource_type=SearchResourceType.VIDEO,
        discovery_query_id="q1",
    )
    ev_free = evaluate_resource_quality(free_vid, goal, cfg, seen)
    assert ev_free.eligible

    ev_dup = evaluate_resource_quality(free_vid, goal, cfg, seen)
    assert not ev_dup.eligible
    assert ev_dup.is_duplicate_of == free_vid.canonical_url


def test_competency_consolidation_and_prerequisite_cycle_detection() -> None:
    """
    Input:
        Duplicate competencies with differing aliases and a separate cyclic competency pair.

    Processing:
        1. Consolidate equivalent beginner competencies while keeping advanced distinct.
        2. Confirm NetworkX validator catches cycles explicitly.

    Output:
        None (asserts provenance preservation and DAG integrity).

    Edge Cases Considered:
        - Beginner and advanced entries with same name remain separate competencies.
    """
    comps = [
        DiscoveredCompetency(
            competency_id="rs_1",
            name="Running Stitch",
            description="Basic stitch.",
            difficulty_level="beginner",
            source_candidate_ids=["c1"],
        ),
        DiscoveredCompetency(
            competency_id="rs_2",
            name="running-stitch!",
            description="Basic stitch variant.",
            difficulty_level="beginner",
            source_candidate_ids=["c2"],
        ),
        DiscoveredCompetency(
            competency_id="rs_adv",
            name="Running Stitch",
            description="Decorative advanced stitch.",
            difficulty_level="advanced",
            prerequisite_ids=["rs_2"],
            source_candidate_ids=["c3"],
        ),
    ]
    merged = consolidate_competencies(comps)
    assert len(merged) == 2
    beg = next(c for c in merged if c.difficulty_level == "beginner")
    adv = next(c for c in merged if c.difficulty_level == "advanced")
    assert set(beg.source_candidate_ids) == {"c1", "c2"}
    assert adv.prerequisite_ids == [beg.competency_id]

    ordered, errs = validate_prerequisite_graph(merged)
    assert not errs
    assert ordered == [beg.competency_id, adv.competency_id]

    cyclic = [
        DiscoveredCompetency(
            competency_id="a", name="A", description="A", prerequisite_ids=["b"]
        ),
        DiscoveredCompetency(
            competency_id="b", name="B", description="B", prerequisite_ids=["a"]
        ),
    ]
    ord_c, err_c = validate_prerequisite_graph(cyclic)
    assert ord_c == []
    assert any("cycle" in e.lower() for e in err_c)


def test_coverage_distinguishes_explanation_vs_contradiction_vs_missing() -> None:
    """
    Input:
        Competencies linked to explanation-only, contradictory, and empty evidence sets.

    Processing:
        1. Classify snippet-level evidence and run `analyze_curriculum_coverage()`.

    Output:
        None (asserts `PARTIALLY_SUPPORTED`, `CONFLICTING_EVIDENCE`, and `MISSING_EVIDENCE`).

    Edge Cases Considered:
        - Conceptual explanation alone never qualifies as `SUPPORTED`.
    """
    goal = LearningGoal(learner_id="L1", raw_goal="origami", target_skill="origami")
    cand = ResourceCandidate(
        candidate_id="c1",
        title="Origami Folding Overview",
        canonical_url="https://example.org/origami-overview",
        provider="tavily",
        resource_type=SearchResourceType.WEB,
        discovery_query_id="q1",
    )
    ev = evaluate_resource_quality(cand, goal, CurriculumPlanningConfig())
    items = classify_instructional_evidence([cand], [ev])

    comps = [
        DiscoveredCompetency(
            competency_id="c_part",
            name="Valley Fold",
            description="Basic fold.",
            source_candidate_ids=["c1"],
        ),
        DiscoveredCompetency(
            competency_id="c_conf",
            name="Base Fold",
            description="Conflicting base.",
            has_contradiction=True,
            contradiction_notes=["Two sources disagree on crease order."],
        ),
        DiscoveredCompetency(
            competency_id="c_miss",
            name="Sink Fold",
            description="Advanced fold.",
            source_candidate_ids=[],
        ),
    ]
    rep = analyze_curriculum_coverage(comps, items)
    by_id = {x.competency_id: x.status for x in rep.items}
    assert by_id["c_part"] == CoverageStatus.PARTIALLY_SUPPORTED
    assert by_id["c_conf"] == CoverageStatus.CONFLICTING_EVIDENCE
    assert by_id["c_miss"] == CoverageStatus.MISSING_EVIDENCE
