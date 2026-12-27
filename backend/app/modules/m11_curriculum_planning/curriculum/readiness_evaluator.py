"""Honest multi-dimensional readiness evaluator preventing metadata-only overstatements."""

from __future__ import annotations

from backend.app.modules.m11_curriculum_planning.schemas import (
    AcquisitionState,
    ClassifiedEvidenceItem,
    CurriculumCoverageReport,
    CurriculumModuleSpec,
    EvidenceLevel,
    ResourceEvaluationResult,
)


def evaluate_curriculum_readiness(
    evaluations: list[ResourceEvaluationResult],
    evidence_items: list[ClassifiedEvidenceItem],
    coverage: CurriculumCoverageReport,
    modules: list[CurriculumModuleSpec],
    dag_errors: list[str],
) -> dict[str, str]:
    """
    Input:
        evaluations (list[ResourceEvaluationResult]): Resource evaluations with acquisition states.
        evidence_items (list[ClassifiedEvidenceItem]): Evidence items with `evidence_level`.
        coverage (CurriculumCoverageReport): Competency coverage report.
        modules (list[CurriculumModuleSpec]): Planned modules whose lesson statuses are updated.
        dag_errors (list[str]): Prerequisite DAG validation errors.

    Processing:
        1. Separate 5 independent readiness dimensions:
           `resource_discovery_status`, `content_ingestion_status`,
           `curriculum_planning_status`, `teaching_readiness_status`,
           `verification_preparation_status`.
        2. Strictly forbid `TEACHING_READY` when only `DISCOVERY_METADATA` exists.
        3. Never emit `REFERENCE_READY` or `VERIFICATION_READY` in Module 11.1.
        4. Assign honest lesson-level `readiness_status`.

    Output:
        dict[str, str]: Dictionary containing the 5 dimensions + summary `readiness_status`.

    Edge Cases Considered:
        - Metadata-only curricula report `content_ingestion_status="METADATA_ONLY"` and
          `teaching_readiness_status="METADATA_ONLY"` (never overstated as `TEACHING_READY`).
    """
    acquired_cids = {
        e.candidate_id
        for e in evaluations
        if e.eligible and e.acquisition_state == AcquisitionState.ACQUIRED
    }
    ingested_levels = {
        EvidenceLevel.ACQUIRED_CONTENT,
        EvidenceLevel.INGESTED_CONTENT,
        EvidenceLevel.SOURCE_GROUNDED_INSTRUCTION,
        EvidenceLevel.VALIDATED_REFERENCE_CANDIDATE,
    }
    has_real_content = bool(acquired_cids) or any(
        ev.evidence_level in ingested_levels for ev in evidence_items
    )

    discovery_st = "DISCOVERY_COMPLETE" if evaluations else "DISCOVERY_PENDING"
    ingestion_st = "CONTENT_INGESTED" if has_real_content else "METADATA_ONLY"
    planning_st = "REQUIRES_REVIEW" if dag_errors else "CURRICULUM_READY"

    if dag_errors:
        teaching_st = "REQUIRES_REVIEW"
    elif not has_real_content:
        teaching_st = "METADATA_ONLY"
    elif coverage.missing_competencies:
        teaching_st = "REQUIRES_ADDITIONAL_EVIDENCE"
    elif coverage.partially_covered_competencies or coverage.missing_assessments:
        teaching_st = "PARTIALLY_VERIFIABLE"
    else:
        teaching_st = "TEACHING_READY"

    # Module 11.1 does NOT extract final expected references or build loss functions.
    verif_st = "NOT_STARTED"

    for mod in modules:
        for les in mod.lessons:
            les_has_content = any(sid in acquired_cids for sid in les.source_candidate_ids)
            if dag_errors:
                les.readiness_status = "REQUIRES_REVIEW"
            elif not les_has_content:
                les.readiness_status = "METADATA_ONLY"
            elif any(c in coverage.missing_competencies for c in les.target_competency_ids):
                les.readiness_status = "REQUIRES_ADDITIONAL_EVIDENCE"
            elif any(
                c in coverage.missing_assessments for c in les.target_competency_ids
            ):
                les.readiness_status = "PARTIALLY_VERIFIABLE"
            else:
                les.readiness_status = "TEACHING_READY"

    return {
        "resource_discovery_status": discovery_st,
        "content_ingestion_status": ingestion_st,
        "curriculum_planning_status": planning_st,
        "teaching_readiness_status": teaching_st,
        "verification_preparation_status": verif_st,
        "readiness_status": teaching_st,
    }
