"""Typed DAG builder and validator for feature requirement dependencies."""

from __future__ import annotations

from collections import deque

from backend.app.modules.m09_skill_generalization.schemas import (
    FeatureDependencyGraph,
    FeatureDependencyNode,
    FeatureRequirement,
)


def build_feature_dependency_graph(
    requirements: list[FeatureRequirement],
) -> FeatureDependencyGraph:
    """
    Input:
        requirements (list[FeatureRequirement]):
            Discovered feature requirements with declared upstream dependencies.

    Processing:
        1. Convert each requirement into a typed `FeatureDependencyNode`.
        2. Verify all referenced dependency IDs exist (detect missing dependencies).
        3. Perform Kahn's topological sort to compute execution order and detect cycles.
        4. Record any validation errors explicitly rather than silently reordering cycles.

    Output:
        FeatureDependencyGraph: Typed DAG with `execution_order`, `is_valid`, and errors.

    Edge Cases Considered:
        - Empty requirement list returns an empty valid graph.
        - Missing dependency references invalidate the graph explicitly.
        - Circular dependencies (`A -> B -> A`) invalidate the graph explicitly.
    """
    errors: list[str] = []
    nodes: list[FeatureDependencyNode] = []
    req_ids = {r.feature_id for r in requirements}

    for req in requirements:
        nodes.append(
            FeatureDependencyNode(
                node_id=req.feature_id,
                feature_id=req.feature_id,
                input_type="rgb_frame" if not req.dependencies else "intermediate_feature",
                output_type=req.feature_type,
                semantic_feature_type=req.feature_type,
                coordinate_space=req.coordinate_space,
                unit=req.measurement_unit,
                dependencies=list(req.dependencies),
                required_capabilities=list(req.required_capabilities),
                estimated_cost_ms=5.0,
            )
        )
        for dep in req.dependencies:
            if dep not in req_ids:
                errors.append(
                    f"Missing dependency '{dep}' required by feature '{req.feature_id}'."
                )

    if errors:
        return FeatureDependencyGraph(
            nodes=nodes,
            execution_order=[],
            is_valid=False,
            validation_errors=errors,
        )

    indegree: dict[str, int] = {r.feature_id: 0 for r in requirements}
    adj: dict[str, list[str]] = {r.feature_id: [] for r in requirements}
    for req in requirements:
        for dep in req.dependencies:
            adj[dep].append(req.feature_id)
            indegree[req.feature_id] += 1

    queue = deque(nid for nid, deg in indegree.items() if deg == 0)
    order: list[str] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for nxt in adj[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if len(order) != len(requirements):
        errors.append("Circular dependency detected in feature requirement graph.")
        return FeatureDependencyGraph(
            nodes=nodes,
            execution_order=[],
            is_valid=False,
            validation_errors=errors,
        )

    return FeatureDependencyGraph(
        nodes=nodes,
        execution_order=order,
        is_valid=True,
        validation_errors=[],
    )
