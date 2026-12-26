"""Duplicate detection, candidate contradiction analysis, and coverage reporting."""

from __future__ import annotations

import re
import uuid

import numpy as np

from backend.app.modules.m05_knowledge.enums import (
    CoverageStatus,
    KnowledgeRelationshipType,
)
from backend.app.modules.m05_knowledge.schemas import (
    KnowledgeCoverageReport,
    KnowledgeRelationship,
    MultimodalKnowledgeUnit,
)

_NEGATION_WORDS = frozenset({"not", "never", "no", "don't", "cannot", "avoid"})
_NUMBER_PATTERN = re.compile(r"\b\d+(?:\.\d+)?\b")


def detect_exact_duplicates(
    new_units: list[MultimodalKnowledgeUnit],
    existing_units: list[MultimodalKnowledgeUnit],
) -> list[KnowledgeRelationship]:
    """
    Input:
        new_units (list[MultimodalKnowledgeUnit]):
            Newly constructed knowledge units for the incoming resource.
        existing_units (list[MultimodalKnowledgeUnit]):
            Existing active knowledge units for the same learner and goal.

    Processing:
        1. Index existing units by `content_hash`.
        2. Record `EQUIVALENT` relationships whenever a new unit matches an existing hash.

    Output:
        list[KnowledgeRelationship]:
            Exact duplicate relationships preserving both source unit IDs.

    Edge Cases Considered:
        - Never deletes or overwrites existing source evidence.
    """
    existing_by_hash = {u.content_hash: u for u in existing_units}
    rels: list[KnowledgeRelationship] = []
    for unit in new_units:
        match = existing_by_hash.get(unit.content_hash)
        if match is not None and match.knowledge_unit_id != unit.knowledge_unit_id:
            rels.append(
                KnowledgeRelationship(
                    source_unit_id=unit.knowledge_unit_id,
                    target_unit_id=match.knowledge_unit_id,
                    relationship_type=KnowledgeRelationshipType.EQUIVALENT,
                    similarity_score=1.0,
                    classification_method="exact_content_hash",
                )
            )
    return rels


def detect_potential_contradictions(
    units: list[MultimodalKnowledgeUnit],
    embeddings: np.ndarray,
    similarity_threshold: float = 0.55,
) -> list[KnowledgeRelationship]:
    """
    Input:
        units (list[MultimodalKnowledgeUnit]):
            Candidate knowledge units in matching order with `embeddings`.
        embeddings (np.ndarray):
            2D array of L2-normalized embeddings `(len(units), dim)`.
        similarity_threshold (float):
            Minimum cosine similarity required before comparing negations/numbers.

    Processing:
        1. Compare pairs `(i, j)` with cosine similarity >= `similarity_threshold`.
        2. Flag `POTENTIAL_CONTRADICTION` when negation polarity differs or numeric
           values conflict on closely aligned statements.

    Output:
        list[KnowledgeRelationship]:
            Detected candidate contradictions (never auto-resolving truth).

    Edge Cases Considered:
        - Returns empty list for fewer than 2 units.
        - Preserves conflicting statements rather than discarding either source.
    """
    if len(units) < 2 or embeddings.shape[0] != len(units):
        return []

    rels: list[KnowledgeRelationship] = []
    for i in range(len(units)):
        tokens_i = set(units[i].normalized_text.lower().split())
        neg_i = bool(tokens_i & _NEGATION_WORDS)
        nums_i = set(_NUMBER_PATTERN.findall(units[i].normalized_text))

        for j in range(i + 1, len(units)):
            sim = float(np.dot(embeddings[i], embeddings[j]))
            if sim < similarity_threshold:
                continue
            tokens_j = set(units[j].normalized_text.lower().split())
            neg_j = bool(tokens_j & _NEGATION_WORDS)
            nums_j = set(_NUMBER_PATTERN.findall(units[j].normalized_text))

            if neg_i != neg_j:
                rels.append(
                    KnowledgeRelationship(
                        source_unit_id=units[i].knowledge_unit_id,
                        target_unit_id=units[j].knowledge_unit_id,
                        relationship_type=KnowledgeRelationshipType.POTENTIAL_CONTRADICTION,
                        similarity_score=round(sim, 4),
                        classification_method="negation_polarity_diff",
                        notes="One statement contains negation while a similar statement does not.",
                    )
                )
            elif nums_i and nums_j and nums_i != nums_j:
                rels.append(
                    KnowledgeRelationship(
                        source_unit_id=units[i].knowledge_unit_id,
                        target_unit_id=units[j].knowledge_unit_id,
                        relationship_type=KnowledgeRelationshipType.POTENTIAL_CONTRADICTION,
                        similarity_score=round(sim, 4),
                        classification_method="numeric_value_diff",
                        notes=(
                            f"Conflicting numbers detected: {sorted(nums_i)} vs {sorted(nums_j)}."
                        ),
                    )
                )
    return rels


def analyze_knowledge_coverage(
    goal_id: uuid.UUID,
    units: list[MultimodalKnowledgeUnit],
) -> KnowledgeCoverageReport:
    """
    Input:
        goal_id (uuid.UUID):
            Target learning goal identifier.
        units (list[MultimodalKnowledgeUnit]):
            Active knowledge units indexed for the learning goal.

    Processing:
        1. Collect distinct knowledge types and instructional roles.
        2. Identify missing expected pedagogical categories (foundational, practice,
           assessment, remedial).
        3. Assign preliminary `CoverageStatus`.

    Output:
        KnowledgeCoverageReport:
            Summary of available coverage and potential gaps.

    Edge Cases Considered:
        - Returns INSUFFICIENT cleanly when zero knowledge units exist.
    """
    types = sorted({u.knowledge_type.value for u in units})
    roles = sorted({r.value for u in units for r in u.instructional_roles})
    expected_roles = {"FOUNDATIONAL", "PRACTICE", "ASSESSMENT", "REMEDIAL"}
    gaps = [f"Missing {role.lower()} evidence." for role in sorted(expected_roles - set(roles))]

    if not units:
        status = CoverageStatus.INSUFFICIENT
    elif not gaps:
        status = CoverageStatus.SUFFICIENT
    else:
        status = CoverageStatus.PARTIAL

    return KnowledgeCoverageReport(
        goal_id=goal_id,
        total_units=len(units),
        available_types=types,
        available_roles=roles,
        potential_gaps=gaps,
        coverage_status=status,
        limitations=["Coverage is estimated strictly from supplied learner resources."],
    )
