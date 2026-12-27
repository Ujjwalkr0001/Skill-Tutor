"""Coverage analyzer distinguishing conceptual explanation vs. demonstration vs. assessment."""

from __future__ import annotations

from backend.app.modules.m11_curriculum_planning.schemas import (
    ClassifiedEvidenceItem,
    CompetencyCoverageItem,
    CoverageStatus,
    CurriculumCoverageReport,
    DiscoveredCompetency,
    EvidenceCategory,
)


def analyze_curriculum_coverage(
    competencies: list[DiscoveredCompetency],
    evidence_items: list[ClassifiedEvidenceItem],
) -> CurriculumCoverageReport:
    """
    Input:
        competencies (list[DiscoveredCompetency]): Consolidated skill competencies.
        evidence_items (list[ClassifiedEvidenceItem]): Classified instructional evidence.

    Processing:
        1. Group evidence roles per `candidate_id`.
        2. For each competency, verify conceptual explanation, practical demonstration,
           and assessment evidence separately.
        3. Flag contradictions as `CONFLICTING_EVIDENCE`, missing all evidence as
           `MISSING_EVIDENCE`, explanation-only as `PARTIALLY_SUPPORTED`, and full triad
           as `SUPPORTED`.

    Output:
        CurriculumCoverageReport: Structured gap lists driving supplementary discovery.

    Edge Cases Considered:
        - A conceptual resource alone never earns `SUPPORTED` practical readiness.
    """
    cats_by_cand: dict[str, set[EvidenceCategory]] = {}
    for ev in evidence_items:
        cats_by_cand.setdefault(ev.candidate_id, set()).add(ev.category)

    items: list[CompetencyCoverageItem] = []
    covered: list[str] = []
    partial: list[str] = []
    missing: list[str] = []
    conflicting: list[str] = []
    miss_demo: list[str] = []
    miss_assess: list[str] = []

    for comp in competencies:
        cats: set[EvidenceCategory] = set()
        for sid in comp.source_candidate_ids:
            cats |= cats_by_cand.get(sid, set())

        has_concept = EvidenceCategory.CONCEPTUAL_EXPLANATION in cats
        has_demo = bool(
            cats
            & {
                EvidenceCategory.PRACTICAL_DEMONSTRATION,
                EvidenceCategory.PROCEDURAL_INSTRUCTION,
            }
        )
        has_assess = bool(
            cats
            & {
                EvidenceCategory.ASSESSMENT_EXAMPLE,
                EvidenceCategory.EXPLICIT_SUCCESS_CRITERION,
            }
        )

        notes: list[str] = []
        if comp.has_contradiction:
            status = CoverageStatus.CONFLICTING_EVIDENCE
            conflicting.append(comp.competency_id)
            notes.extend(comp.contradiction_notes or ["Conflicting explanations across sources."])
        elif not comp.source_candidate_ids or not cats:
            status = CoverageStatus.MISSING_EVIDENCE
            missing.append(comp.competency_id)
            miss_demo.append(comp.competency_id)
            miss_assess.append(comp.competency_id)
            notes.append("No eligible source evidence linked to this competency.")
        elif has_concept and has_demo and has_assess:
            status = CoverageStatus.SUPPORTED
            covered.append(comp.competency_id)
        else:
            status = CoverageStatus.PARTIALLY_SUPPORTED
            partial.append(comp.competency_id)
            if not has_demo:
                miss_demo.append(comp.competency_id)
                notes.append("Missing practical demonstration.")
            if not has_assess:
                miss_assess.append(comp.competency_id)
                notes.append("Missing explicit assessment/verification example.")

        items.append(
            CompetencyCoverageItem(
                competency_id=comp.competency_id,
                competency_name=comp.name,
                status=status,
                has_conceptual_evidence=has_concept,
                has_practical_demonstration=has_demo,
                has_assessment_evidence=has_assess,
                supporting_candidate_ids=list(comp.source_candidate_ids),
                notes=notes,
            )
        )

    return CurriculumCoverageReport(
        required_competencies=[c.competency_id for c in competencies],
        covered_competencies=covered,
        partially_covered_competencies=partial,
        missing_competencies=missing,
        conflicting_competencies=conflicting,
        missing_demonstrations=miss_demo,
        missing_assessments=miss_assess,
        items=items,
    )
