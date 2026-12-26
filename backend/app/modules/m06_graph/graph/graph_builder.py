"""Builds a validated procedural knowledge graph snapshot from Module 5 knowledge units."""

from __future__ import annotations

import uuid

from backend.app.modules.m05_knowledge.enums import KnowledgeType
from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit
from backend.app.modules.m06_graph.enums import (
    CoreNodeType,
    CoreRelationshipType,
    GraphValidationStatus,
    PrerequisiteType,
)
from backend.app.modules.m06_graph.graph.dependency_graph import (
    build_learning_dependency_graph,
    detect_prerequisite_cycles,
)
from backend.app.modules.m06_graph.profiling import build_context_profile
from backend.app.modules.m06_graph.resolution import resolve_entity_candidates
from backend.app.modules.m06_graph.schemas import (
    ActionSpecification,
    CommonMistake,
    Correction,
    ExpectedState,
    GraphChangeSet,
    GraphEdge,
    GraphNode,
    ProceduralGraphSnapshot,
    SuccessCriterion,
)
from backend.app.modules.m06_graph.verification import build_expected_state_and_action_spec


def _make_edge(
    source_id: str,
    target_id: str,
    rel_type: CoreRelationshipType,
    evidence_ids: list[str],
    graph_version: int,
    prerequisite_type: PrerequisiteType | None = None,
) -> GraphEdge:
    """
    Input:
        source_id (str):
            Origin node ID.
        target_id (str):
            Destination node ID.
        rel_type (CoreRelationshipType):
            Core ontology relationship label.
        evidence_ids (list[str]):
            Supporting source knowledge unit / artifact IDs.
        graph_version (int):
            Graph version tag.
        prerequisite_type (PrerequisiteType | None):
            Optional dependency category for `REQUIRES` edges.

    Processing:
        1. Instantiate a typed `GraphEdge` with a unique ID and provenance list.

    Output:
        GraphEdge:
            Constructed graph relationship.

    Edge Cases Considered:
        - Copies `evidence_ids` list to avoid accidental mutation.
    """
    return GraphEdge(
        relationship_id=f"rel_{uuid.uuid4().hex[:12]}",
        source_node_id=source_id,
        target_node_id=target_id,
        relationship_type=rel_type,
        prerequisite_type=prerequisite_type,
        source_evidence_ids=list(evidence_ids),
        validation_status=GraphValidationStatus.SOURCE_SUPPORTED,
        graph_version=graph_version,
    )


def build_procedural_graph_snapshot(
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    target_skill: str,
    learning_objective: str,
    knowledge_units: list[MultimodalKnowledgeUnit],
    graph_version: int = 1,
) -> ProceduralGraphSnapshot:
    """
    Input:
        learner_id (uuid.UUID):
            Owning learner identifier.
        goal_id (uuid.UUID):
            Target learning goal identifier.
        target_skill (str):
            Skill name (arbitrary, skill-agnostic).
        learning_objective (str):
            Learner's stated learning objective.
        knowledge_units (list[MultimodalKnowledgeUnit]):
            Active Module 5 knowledge units for this goal.
        graph_version (int):
            Version number assigned to the published graph snapshot.

    Processing:
        1. Build bounded `ContextProfile` from learner goal and knowledge units.
        2. Create canonical `Skill` and primary `Procedure` nodes (deduplicating via
           `resolve_entity_candidates()`).
        3. Convert procedural step units into `PracticalStep`, `ExpectedState`,
           `ActionSpecification`, and `SuccessCriterion` nodes with `PRECEDES` and
           `REQUIRES` edges.
        4. Convert warning/mistake units into `CommonMistake` + `Correction` nodes.
        5. Convert concept/formula/explanation units into `Concept` nodes.
        6. Run NetworkX prerequisite cycle detection and emit `GraphChangeSet`.

    Output:
        ProceduralGraphSnapshot:
            Complete validated procedural knowledge graph snapshot and change set.

    Edge Cases Considered:
        - Handles empty `knowledge_units` cleanly by returning just Skill + Procedure nodes.
        - Links every extracted node and edge back to supporting `knowledge_unit_id`.
    """
    context_profile = build_context_profile(
        learner_id=learner_id,
        goal_id=goal_id,
        target_skill=target_skill,
        learning_objective=learning_objective,
        knowledge_units=knowledge_units,
    )

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    expected_states: list[ExpectedState] = []
    action_specs: list[ActionSpecification] = []
    criteria: list[SuccessCriterion] = []
    mistakes: list[CommonMistake] = []
    corrections: list[Correction] = []
    warnings: list[str] = []

    skill_node = GraphNode(
        node_id=f"skill_{goal_id.hex[:12]}",
        node_type=CoreNodeType.SKILL,
        name=target_skill,
        description=learning_objective,
        learner_id=learner_id,
        goal_id=goal_id,
        graph_version=graph_version,
    )
    nodes.append(skill_node)

    procedure_node = GraphNode(
        node_id=f"proc_{goal_id.hex[:12]}_main",
        node_type=CoreNodeType.PROCEDURE,
        name=f"{target_skill} Core Procedure",
        description=learning_objective,
        learner_id=learner_id,
        goal_id=goal_id,
        graph_version=graph_version,
    )
    nodes.append(procedure_node)
    edges.append(
        _make_edge(
            skill_node.node_id,
            procedure_node.node_id,
            CoreRelationshipType.HAS_PROCEDURE,
            [],
            graph_version,
        )
    )

    prev_step_id: str | None = None
    affected_step_ids: list[str] = []
    affected_es_ids: list[str] = []

    for unit in knowledge_units:
        ku_node = GraphNode(
            node_id=unit.knowledge_unit_id,
            node_type=CoreNodeType.KNOWLEDGE_UNIT,
            name=unit.title,
            description=unit.normalized_text[:240],
            learner_id=learner_id,
            goal_id=goal_id,
            source_evidence_ids=[unit.knowledge_unit_id, *unit.source_artifact_ids],
            graph_version=graph_version,
        )
        nodes.append(ku_node)

        if unit.knowledge_type in (
            KnowledgeType.PROCEDURAL_STEP,
            KnowledgeType.PROCEDURE,
            KnowledgeType.WORKED_EXAMPLE,
        ):
            step_id = f"step_{unit.knowledge_unit_id[-12:]}"
            step_node = GraphNode(
                node_id=step_id,
                node_type=CoreNodeType.PRACTICAL_STEP,
                name=unit.title,
                description=unit.normalized_text,
                learner_id=learner_id,
                goal_id=goal_id,
                source_evidence_ids=[unit.knowledge_unit_id],
                graph_version=graph_version,
            )
            nodes.append(step_node)
            affected_step_ids.append(step_id)
            edges.append(
                _make_edge(
                    procedure_node.node_id,
                    step_id,
                    CoreRelationshipType.HAS_STEP,
                    [unit.knowledge_unit_id],
                    graph_version,
                )
            )
            edges.append(
                _make_edge(
                    step_id,
                    ku_node.node_id,
                    CoreRelationshipType.SUPPORTED_BY,
                    [unit.knowledge_unit_id],
                    graph_version,
                )
            )

            if prev_step_id is not None:
                edges.append(
                    _make_edge(
                        prev_step_id,
                        step_id,
                        CoreRelationshipType.PRECEDES,
                        [unit.knowledge_unit_id],
                        graph_version,
                    )
                )
                edges.append(
                    _make_edge(
                        step_id,
                        prev_step_id,
                        CoreRelationshipType.REQUIRES,
                        [unit.knowledge_unit_id],
                        graph_version,
                        prerequisite_type=PrerequisiteType.PRACTICAL,
                    )
                )
            prev_step_id = step_id

            es, act_spec, step_crits = build_expected_state_and_action_spec(
                unit, step_id, procedure_node.node_id, graph_version=graph_version
            )
            expected_states.append(es)
            action_specs.append(act_spec)
            criteria.extend(step_crits)
            affected_es_ids.append(es.expected_state_id)

            es_node = GraphNode(
                node_id=es.expected_state_id,
                node_type=CoreNodeType.EXPECTED_STATE,
                name=es.state_name,
                description=es.learning_objective,
                learner_id=learner_id,
                goal_id=goal_id,
                source_evidence_ids=[unit.knowledge_unit_id],
                graph_version=graph_version,
            )
            nodes.append(es_node)
            edges.append(
                _make_edge(
                    step_id,
                    es_node.node_id,
                    CoreRelationshipType.HAS_EXPECTED_STATE,
                    [unit.knowledge_unit_id],
                    graph_version,
                )
            )

        elif unit.knowledge_type in (KnowledgeType.SAFETY_WARNING, KnowledgeType.COMMON_MISTAKE):
            mistake = CommonMistake(
                mistake_id=f"mistake_{unit.knowledge_unit_id[-12:]}",
                name=unit.title,
                description=unit.normalized_text,
                related_step_ids=[prev_step_id] if prev_step_id else [],
                source_evidence_ids=[unit.knowledge_unit_id],
            )
            correction = Correction(
                correction_id=f"corr_{unit.knowledge_unit_id[-12:]}",
                description=f"Review and follow: {unit.title}",
                related_mistake_ids=[mistake.mistake_id],
                remedial_knowledge_unit_ids=[unit.knowledge_unit_id],
                source_evidence_ids=[unit.knowledge_unit_id],
            )
            mistake.correction_ids.append(correction.correction_id)
            mistakes.append(mistake)
            corrections.append(correction)

            m_node = GraphNode(
                node_id=mistake.mistake_id,
                node_type=CoreNodeType.COMMON_MISTAKE,
                name=mistake.name,
                description=mistake.description,
                learner_id=learner_id,
                goal_id=goal_id,
                source_evidence_ids=[unit.knowledge_unit_id],
                graph_version=graph_version,
            )
            c_node = GraphNode(
                node_id=correction.correction_id,
                node_type=CoreNodeType.CORRECTION,
                name="Correction",
                description=correction.description,
                learner_id=learner_id,
                goal_id=goal_id,
                source_evidence_ids=[unit.knowledge_unit_id],
                graph_version=graph_version,
            )
            nodes.extend([m_node, c_node])
            edges.append(
                _make_edge(
                    m_node.node_id,
                    c_node.node_id,
                    CoreRelationshipType.CORRECTED_BY,
                    [unit.knowledge_unit_id],
                    graph_version,
                )
            )
            if prev_step_id is not None:
                edges.append(
                    _make_edge(
                        prev_step_id,
                        m_node.node_id,
                        CoreRelationshipType.HAS_MISTAKE,
                        [unit.knowledge_unit_id],
                        graph_version,
                    )
                )

        else:
            decision, existing = resolve_entity_candidates(
                unit.title, CoreNodeType.CONCEPT, nodes
            )
            if decision.value == "MERGE" and existing is not None:
                if unit.knowledge_unit_id not in existing.source_evidence_ids:
                    existing.source_evidence_ids.append(unit.knowledge_unit_id)
                edges.append(
                    _make_edge(
                        existing.node_id,
                        ku_node.node_id,
                        CoreRelationshipType.EXPLAINED_BY,
                        [unit.knowledge_unit_id],
                        graph_version,
                    )
                )
            else:
                concept_node = GraphNode(
                    node_id=f"concept_{unit.knowledge_unit_id[-12:]}",
                    node_type=CoreNodeType.CONCEPT,
                    name=unit.title,
                    description=unit.normalized_text,
                    learner_id=learner_id,
                    goal_id=goal_id,
                    source_evidence_ids=[unit.knowledge_unit_id],
                    graph_version=graph_version,
                )
                nodes.append(concept_node)
                edges.append(
                    _make_edge(
                        skill_node.node_id,
                        concept_node.node_id,
                        CoreRelationshipType.CONTAINS,
                        [unit.knowledge_unit_id],
                        graph_version,
                    )
                )
                edges.append(
                    _make_edge(
                        concept_node.node_id,
                        ku_node.node_id,
                        CoreRelationshipType.EXPLAINED_BY,
                        [unit.knowledge_unit_id],
                        graph_version,
                    )
                )

    dep_graph = build_learning_dependency_graph(edges)
    cycles = detect_prerequisite_cycles(dep_graph)
    if cycles:
        warnings.append(f"Detected {len(cycles)} hard prerequisite cycle(s) requiring review.")

    change_set = GraphChangeSet(
        graph_change_set_id=f"gcs_{uuid.uuid4().hex[:14]}",
        learner_id=learner_id,
        goal_id=goal_id,
        graph_version=graph_version,
        added_node_ids=[n.node_id for n in nodes],
        added_relationship_ids=[e.relationship_id for e in edges],
        affected_procedure_ids=[procedure_node.node_id],
        affected_step_ids=affected_step_ids,
        affected_expected_state_ids=affected_es_ids,
        prerequisite_cycles=cycles,
    )

    return ProceduralGraphSnapshot(
        learner_id=learner_id,
        goal_id=goal_id,
        graph_version=graph_version,
        context_profile=context_profile,
        nodes=nodes,
        edges=edges,
        expected_states=expected_states,
        action_specifications=action_specs,
        success_criteria=criteria,
        common_mistakes=mistakes,
        corrections=corrections,
        prerequisite_cycles=cycles,
        validation_warnings=warnings,
        change_set=change_set,
    )
