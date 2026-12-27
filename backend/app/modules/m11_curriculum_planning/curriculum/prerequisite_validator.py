"""Deterministic NetworkX prerequisite DAG validation and topological sequencing."""

from __future__ import annotations

import networkx as nx
from backend.app.modules.m11_curriculum_planning.schemas import DiscoveredCompetency


def validate_prerequisite_graph(
    competencies: list[DiscoveredCompetency],
) -> tuple[list[str], list[str]]:
    """
    Input:
        competencies (list[DiscoveredCompetency]): Consolidated competencies with hard prereqs.

    Processing:
        1. Build a directed NetworkX graph from `prerequisite_id -> competency_id`.
        2. Detect missing prerequisite references explicitly.
        3. Check `nx.is_directed_acyclic_graph()` to block invalid prerequisite cycles.
        4. Return `list(nx.topological_sort(graph))` when valid.

    Output:
        tuple[list[str], list[str]]: `(ordered_competency_ids, validation_errors)`.

    Edge Cases Considered:
        - Empty list returns `([], [])`.
        - Cycles report exact offending cycle edge info and return empty order safely.
    """
    if not competencies:
        return [], []

    valid_ids = {c.competency_id for c in competencies}
    errors: list[str] = []
    graph = nx.DiGraph()

    for comp in competencies:
        graph.add_node(comp.competency_id)
    for comp in competencies:
        for pid in comp.prerequisite_ids:
            if pid not in valid_ids:
                errors.append(
                    f"Missing prerequisite '{pid}' referenced by '{comp.competency_id}'."
                )
                continue
            graph.add_edge(pid, comp.competency_id)

    if not nx.is_directed_acyclic_graph(graph):
        try:
            cycle = nx.find_cycle(graph)
            cycle_str = " -> ".join(f"{u}->{v}" for u, v in cycle)
            errors.append(f"Invalid prerequisite cycle detected: {cycle_str}.")
        except nx.NetworkXNoCycle:
            errors.append("Invalid prerequisite cycle detected.")
        return [], errors

    return list(nx.topological_sort(graph)), errors
