"""Consolidates equivalent competencies while preserving distinct objectives & conflicts."""

from __future__ import annotations

import re

from backend.app.modules.m11_curriculum_planning.schemas import DiscoveredCompetency


def _canonical_name(name: str) -> str:
    """
    Input:
        name (str): Human-readable competency label.

    Processing:
        1. Lowercase, strip punctuation, and collapse whitespace.

    Output:
        str: Canonical normalized label for exact/alias consolidation.

    Edge Cases Considered:
        - Empty string returns `""`.
    """
    return " ".join(re.findall(r"[a-z0-9]+", name.lower()))


def consolidate_competencies(
    competencies: list[DiscoveredCompetency],
) -> list[DiscoveredCompetency]:
    """
    Input:
        competencies (list[DiscoveredCompetency]): Raw extracted competencies across resources.

    Processing:
        1. Merge entries sharing identical `competency_id` or normalized name (same difficulty).
        2. Preserve distinct difficulty levels rather than blindly collapsing beginner vs. advanced.
        3. Union `source_candidate_ids`, `prerequisite_ids`, `common_mistakes`, and `aliases`.

    Output:
        list[DiscoveredCompetency]: Consolidated list with preserved source provenance.

    Edge Cases Considered:
        - Remaps merged prerequisite IDs to surviving canonical IDs so DAG edges remain intact.
    """
    by_key: dict[tuple[str, str], DiscoveredCompetency] = {}
    id_remap: dict[str, str] = {}

    for comp in competencies:
        norm = _canonical_name(comp.name) or comp.competency_id
        key = (norm, comp.difficulty_level.lower())
        if key in by_key:
            existing = by_key[key]
            id_remap[comp.competency_id] = existing.competency_id
            if comp.name != existing.name and comp.name not in existing.aliases:
                existing.aliases.append(comp.name)
            for sid in comp.source_candidate_ids:
                if sid not in existing.source_candidate_ids:
                    existing.source_candidate_ids.append(sid)
            for pid in comp.prerequisite_ids:
                if pid != existing.competency_id and pid not in existing.prerequisite_ids:
                    existing.prerequisite_ids.append(pid)
            for m in comp.common_mistakes:
                if m not in existing.common_mistakes:
                    existing.common_mistakes.append(m)
            for c in comp.supporting_concepts:
                if c not in existing.supporting_concepts:
                    existing.supporting_concepts.append(c)
            if comp.has_contradiction:
                existing.has_contradiction = True
                existing.contradiction_notes.extend(comp.contradiction_notes)
        else:
            copied = comp.model_copy(deep=True)
            by_key[key] = copied
            id_remap[comp.competency_id] = copied.competency_id

    result = list(by_key.values())
    valid_ids = {c.competency_id for c in result}
    for comp in result:
        remapped: list[str] = []
        for pid in comp.prerequisite_ids:
            target = id_remap.get(pid, pid)
            if target in valid_ids and target != comp.competency_id and target not in remapped:
                remapped.append(target)
        comp.prerequisite_ids = remapped
    return result
