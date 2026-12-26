"""Entity normalization and context-aware entity resolution."""

from __future__ import annotations

import unicodedata

from backend.app.modules.m06_graph.enums import CoreNodeType, ResolutionDecision
from backend.app.modules.m06_graph.schemas import GraphNode

_ALIAS_MAP: dict[str, str] = {
    "ms powerpoint": "microsoft powerpoint",
    "powerpoint": "microsoft powerpoint",
    "ms excel": "microsoft excel",
    "excel": "microsoft excel",
}

_DISTINCT_PAIRS: frozenset[frozenset[str]] = frozenset(
    {
        frozenset({"animation", "transition"}),
        frozenset({"row", "column"}),
        frozenset({"list", "tuple"}),
    }
)


def normalize_entity_name(name: str, preserve_case: bool = False) -> str:
    """
    Input:
        name (str):
            Raw entity or concept mention text.
        preserve_case (bool):
            When True (e.g., code identifiers), preserves exact capitalization.

    Processing:
        1. Apply Unicode NFC normalization and collapse surrounding/inner whitespace.
        2. Lowercase only when `preserve_case` is False.

    Output:
        str:
            Normalized entity name string.

    Edge Cases Considered:
        - Preserves case-sensitive code symbols like `calculateTotal` when requested.
    """
    nfc = unicodedata.normalize("NFC", name)
    collapsed = " ".join(nfc.strip().split())
    return collapsed if preserve_case else collapsed.lower()


def resolve_entity_candidates(
    candidate_name: str,
    candidate_type: CoreNodeType,
    existing_nodes: list[GraphNode],
    preserve_case: bool = False,
) -> tuple[ResolutionDecision, GraphNode | None]:
    """
    Input:
        candidate_name (str):
            Newly extracted entity name.
        candidate_type (CoreNodeType):
            Core ontology node type of the candidate.
        existing_nodes (list[GraphNode]):
            Existing canonical nodes in the learner-goal graph.
        preserve_case (bool):
            Whether case distinctions are semantically significant.

    Processing:
        1. Normalize candidate name and apply known safe alias mapping.
        2. Compare against existing nodes of the same `node_type`.
        3. Explicitly refuse to merge known distinct concept pairs (`Animation` vs `Transition`).
        4. Return `MERGE` on exact normalized/alias match; otherwise `CREATE_NEW`.

    Output:
        tuple[ResolutionDecision, GraphNode | None]:
            `(decision, matched_existing_node_or_none)`.

    Edge Cases Considered:
        - Never merges incompatible node types (e.g., Tool vs Concept).
        - Prevents false merges between semantically close but distinct actions.
    """
    norm_cand = normalize_entity_name(candidate_name, preserve_case=preserve_case)
    canonical_cand = _ALIAS_MAP.get(norm_cand, norm_cand) if not preserve_case else norm_cand

    for node in existing_nodes:
        if node.node_type != candidate_type:
            continue
        norm_exist = normalize_entity_name(node.name, preserve_case=preserve_case)
        canonical_exist = (
            _ALIAS_MAP.get(norm_exist, norm_exist) if not preserve_case else norm_exist
        )

        if frozenset({norm_cand.lower(), norm_exist.lower()}) in _DISTINCT_PAIRS:
            continue

        alias_norms = {normalize_entity_name(a, preserve_case=preserve_case) for a in node.aliases}
        if canonical_cand == canonical_exist or norm_cand in alias_norms:
            return ResolutionDecision.MERGE, node

    return ResolutionDecision.CREATE_NEW, None
