"""NetworkX learning dependency graph analysis and cycle detection."""

from __future__ import annotations

import networkx as nx
from backend.app.modules.m06_graph.enums import CoreRelationshipType, PrerequisiteType
from backend.app.modules.m06_graph.schemas import GraphEdge


def build_learning_dependency_graph(edges: list[GraphEdge]) -> nx.DiGraph:
    """
    Input:
        edges (list[GraphEdge]):
            Graph relationships; only hard `REQUIRES` edges (excluding `RECOMMENDED`)
            are included in the dependency DAG.

    Processing:
        1. Create an empty directed graph `nx.DiGraph`.
        2. Add directed edge `(target_node_id -> source_node_id)` for each hard
           prerequisite so prerequisites point toward dependents (study order).

    Output:
        nx.DiGraph:
            Directed prerequisite dependency graph.

    Edge Cases Considered:
        - Excludes soft `RECOMMENDED` prerequisites from hard cycle checks.
        - Returns empty DiGraph when no hard prerequisite edges exist.
    """
    graph = nx.DiGraph()
    for edge in edges:
        if edge.relationship_type != CoreRelationshipType.REQUIRES:
            continue
        if edge.prerequisite_type == PrerequisiteType.RECOMMENDED:
            continue
        graph.add_edge(edge.target_node_id, edge.source_node_id)
    return graph


def detect_prerequisite_cycles(
    dependency_graph: nx.DiGraph,
    max_cycles: int = 25,
) -> list[list[str]]:
    """
    Input:
        dependency_graph (nx.DiGraph):
            Directed graph containing concept/step IDs as nodes and hard
            prerequisite dependencies as directed edges.
        max_cycles (int):
            Upper bound on returned cycles to prevent combinatorial explosion.

    Processing:
        1. Validate that `dependency_graph` is directed.
        2. Iterate `nx.simple_cycles(dependency_graph)` up to `max_cycles`.
        3. Return detected cycles without modifying the graph.

    Output:
        list[list[str]]:
            List of prerequisite cycles; each inner list holds node IDs in one cycle.

    Edge Cases Considered:
        - Empty graphs return `[]`.
        - Self-dependencies (`a -> a`) are detected as 1-node cycles.
        - Bounds cycle enumeration via `max_cycles`.
    """
    if not dependency_graph.is_directed():
        raise ValueError("Dependency graph must be a directed graph.")
    if dependency_graph.number_of_nodes() == 0:
        return []

    cycles: list[list[str]] = []
    for cycle in nx.simple_cycles(dependency_graph):
        cycles.append([str(node) for node in cycle])
        if len(cycles) >= max_cycles:
            break
    return cycles


def identify_foundational_concepts(dependency_graph: nx.DiGraph) -> list[str]:
    """
    Input:
        dependency_graph (nx.DiGraph):
            Directed prerequisite dependency graph (`prereq -> dependent`).

    Processing:
        1. Select all nodes with in-degree 0 (no hard prerequisites).

    Output:
        list[str]:
            Sorted list of foundational node identifiers.

    Edge Cases Considered:
        - Returns empty list for empty graphs or pure cycles.
    """
    return sorted(
        str(node) for node, in_deg in dependency_graph.in_degree() if in_deg == 0
    )


def get_transitive_prerequisites(
    dependency_graph: nx.DiGraph,
    node_id: str,
) -> list[str]:
    """
    Input:
        dependency_graph (nx.DiGraph):
            Directed prerequisite dependency graph (`prereq -> dependent`).
        node_id (str):
            Target concept or step identifier.

    Processing:
        1. Return `[]` if `node_id` is absent from the graph.
        2. Return sorted `nx.ancestors(dependency_graph, node_id)`.

    Output:
        list[str]:
            All direct and transitive prerequisite node IDs.

    Edge Cases Considered:
        - Handles missing nodes and disconnected components cleanly.
    """
    if node_id not in dependency_graph:
        return []
    return sorted(str(anc) for anc in nx.ancestors(dependency_graph, node_id))
