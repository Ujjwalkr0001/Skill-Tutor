"""Classifies instructional evidence extracted from eligible evaluated resources."""

from __future__ import annotations

from backend.app.modules.m10_resource_discovery.schemas import ResourceCandidate
from backend.app.modules.m11_curriculum_planning.schemas import (
    AcquisitionState,
    ClassifiedEvidenceItem,
    EvidenceLevel,
    ResourceEvaluationResult,
)


def classify_instructional_evidence(
    candidates: list[ResourceCandidate],
    evaluations: list[ResourceEvaluationResult],
) -> list[ClassifiedEvidenceItem]:
    """
    Input:
        candidates (list[ResourceCandidate]): Normalized candidate records.
        evaluations (list[ResourceEvaluationResult]): Corresponding quality evaluations.

    Processing:
        1. Skip ineligible or duplicate resources.
        2. Assign explicit `EvidenceLevel` distinguishing `ACQUIRED_CONTENT` /
           `INGESTED_CONTENT` from `DISCOVERY_METADATA`.
        3. Preserve `candidate_id`, `artifact_id`, canonical URL provenance, and limitations.

    Output:
        list[ClassifiedEvidenceItem]: Source-grounded instructional evidence items.

    Edge Cases Considered:
        - Marks snippet-derived roles honestly as `DISCOVERY_METADATA` +
          `explicit_in_source=False` when content bytes were not acquired.
    """
    eval_map = {e.candidate_id: e for e in evaluations}
    items: list[ClassifiedEvidenceItem] = []

    for cand in candidates:
        ev = eval_map.get(cand.candidate_id)
        if ev is None or not ev.eligible:
            continue
        has_body = bool(cand.metadata.get("ingested_content"))
        art_id = (
            str(cand.metadata["artifact_id"]) if cand.metadata.get("artifact_id") else None
        )
        level = (
            EvidenceLevel.INGESTED_CONTENT
            if (has_body and ev.acquisition_state == AcquisitionState.ACQUIRED)
            else EvidenceLevel.DISCOVERY_METADATA
        )
        for cat in ev.evidence_categories:
            items.append(
                ClassifiedEvidenceItem(
                    candidate_id=cand.candidate_id,
                    category=cat,
                    evidence_level=level,
                    artifact_id=art_id,
                    summary=f"{cand.title}: {(cand.description or 'metadata only')[:180]}",
                    explicit_in_source=has_body,
                    source_ref=cand.canonical_url,
                    limitations=(
                        []
                        if has_body
                        else ["Classified from discovery metadata/snippet prior to ingestion."]
                    ),
                )
            )
    return items
