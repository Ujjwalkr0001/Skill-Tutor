"""Deterministic candidate procedural step extractor prepared for Module 6."""

from __future__ import annotations

import re
import uuid

from backend.app.modules.m04_ingestion.enums import CandidateType
from backend.app.modules.m04_ingestion.schemas import ProceduralCandidate, SourceArtifact

_ACTION_VERBS = re.compile(
    r"\b(open|click|select|enter|type|press|insert|create|draw|stitch|cut|fold|"
    r"calculate|apply|save|configure|run|install|measure|align|connect)\b",
    re.IGNORECASE,
)
_WARNING_MARKERS = re.compile(r"\b(warning|caution|avoid|do not|never|careful)\b", re.IGNORECASE)


def extract_procedural_candidates(
    resource_version_id: uuid.UUID,
    artifacts: list[SourceArtifact],
) -> list[ProceduralCandidate]:
    """
    Input:
        resource_version_id (uuid.UUID):
            Target resource version ID.
        artifacts (list[SourceArtifact]):
            Extracted SourceArtifacts containing `original_text`.

    Processing:
        1. Inspect each artifact's text line by line.
        2. Classify warning statements as `WARNING`.
        3. Classify actionable instruction lines containing procedural verbs as
           `PROCEDURAL_STEP`.
        4. Tag every candidate as `UNVALIDATED_CANDIDATE` with source provenance IDs.

    Output:
        list[ProceduralCandidate]:
            Ordered list of candidate steps and warnings ready for Module 6 validation.

    Edge Cases Considered:
        - Never creates final knowledge graph nodes directly.
        - Returns empty list when no textual artifacts exist.
    """
    candidates: list[ProceduralCandidate] = []
    for art in artifacts:
        if not art.original_text:
            continue
        for raw_line in art.original_text.splitlines():
            line = raw_line.strip().lstrip("-*0123456789.) ")
            if len(line) < 6:
                continue

            ctype: CandidateType | None = None
            if _WARNING_MARKERS.search(line):
                ctype = CandidateType.WARNING
            elif _ACTION_VERBS.search(line):
                ctype = CandidateType.PROCEDURAL_STEP

            if ctype is not None:
                candidates.append(
                    ProceduralCandidate(
                        candidate_id=f"candidate_{len(candidates) + 1:04d}",
                        resource_version_id=resource_version_id,
                        candidate_type=ctype,
                        description=line[:300],
                        source_evidence_ids=[art.artifact_id],
                        extraction_method="deterministic_rule",
                        validation_status="UNVALIDATED_CANDIDATE",
                        confidence=None,
                        limitations=[
                            "Candidate extracted deterministically; awaiting Module 6 validation."
                        ],
                    )
                )
    return candidates
