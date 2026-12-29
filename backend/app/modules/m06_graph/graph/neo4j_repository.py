"""Official Neo4j Python driver repository using parameterized batch UNWIND Cypher."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

import certifi
from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError, ValidationError
from backend.app.modules.m06_graph.enums import CoreNodeType, CoreRelationshipType
from backend.app.modules.m06_graph.schemas import GraphEdge, GraphNode, ProceduralGraphSnapshot

if TYPE_CHECKING:
    from neo4j import AsyncDriver

_ALLOWED_NODE_LABELS = frozenset(t.value for t in CoreNodeType)
_ALLOWED_REL_TYPES = frozenset(t.value for t in CoreRelationshipType)


def create_neo4j_driver(settings: AppSettings) -> AsyncDriver:
    """
    Input:
        settings (AppSettings):
            Application settings containing `neo4j_uri`, `neo4j_username`, and `neo4j_password`.

    Processing:
        1. Verify all three Neo4j credentials are set and non-empty.
        2. Instantiate and return `AsyncGraphDatabase.driver(...)`.

    Output:
        AsyncDriver:
            Configured async Neo4j driver instance.

    Edge Cases Considered:
        - Raises ConfigurationError clearly if any credential is missing.
        - Never logs or exposes `neo4j_password`.
    """
    from neo4j import AsyncGraphDatabase, TrustCustomCAs
    if (
        not settings.neo4j_uri
        or not settings.neo4j_username
        or settings.neo4j_password is None
    ):
        raise ConfigurationError(
            message=(
                "NEO4J_URI, NEO4J_USERNAME, and NEO4J_PASSWORD must be configured in .env "
                "to connect to Neo4j."
            ),
            details={"component": "neo4j"},
        )
    uri = settings.neo4j_uri.strip()
    auth = (settings.neo4j_username, settings.neo4j_password.get_secret_value())
    if uri.startswith("neo4j+s://"):
        base_uri = "neo4j://" + uri[len("neo4j+s://") :]
        return AsyncGraphDatabase.driver(
            base_uri,
            auth=auth,
            encrypted=True,
            trusted_certificates=TrustCustomCAs(certifi.where()),
        )
    return AsyncGraphDatabase.driver(uri, auth=auth)


class Neo4jGraphRepository:
    """Persists and queries learner-goal isolated procedural graphs in Neo4j."""

    def __init__(self, driver: AsyncDriver, database: str = "neo4j") -> None:
        """
        Input:
            driver (AsyncDriver):
                Active async Neo4j driver.
            database (str):
                Target Neo4j database name.

        Processing:
            1. Store driver and database name references.

        Output:
            None: Initializes Neo4jGraphRepository.

        Edge Cases Considered:
            - Supports Neo4j AuraDB (`database='neo4j'`) and local Community Edition.
        """
        self._driver = driver
        self._database = database

    async def verify_connectivity(self) -> bool:
        """
        Input:
            None.

        Processing:
            1. Call `await self._driver.verify_connectivity()`.

        Output:
            bool:
                True if Neo4j responds, False on connectivity failure.

        Edge Cases Considered:
            - Returns False cleanly instead of leaking credentials on connection errors.
        """
        try:
            await self._driver.verify_connectivity()
            return True
        except Exception:
            return False

    async def initialize_constraints(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Create uniqueness constraint on `:HVNode(node_id)` for fast idempotent MERGE.

        Output:
            None: Ensures Neo4j schema constraints exist.

        Edge Cases Considered:
            - Uses `IF NOT EXISTS` so repeated calls are idempotent.
        """
        cypher = (
            "CREATE CONSTRAINT hv_node_id_unique IF NOT EXISTS "
            "FOR (n:HVNode) REQUIRE n.node_id IS UNIQUE"
        )
        async with self._driver.session(database=self._database) as session:
            await session.run(cypher)

    async def persist_snapshot(self, snapshot: ProceduralGraphSnapshot) -> tuple[int, int]:
        """
        Input:
            snapshot (ProceduralGraphSnapshot):
                Validated procedural graph snapshot to persist.

        Processing:
            1. Group nodes by validated `CoreNodeType` and upsert using batch `UNWIND` + `MERGE`.
            2. Group edges by validated `CoreRelationshipType` and upsert using batch `UNWIND`.
            3. Enforce strict allowlists for node labels and relationship types to prevent
               Cypher injection.

        Output:
            tuple[int, int]:
                `(persisted_node_count, persisted_edge_count)`.

        Edge Cases Considered:
            - Rejects any non-ontology label or relationship type with ValidationError.
            - Never interpolates user strings into Cypher query text.
        """
        nodes_by_type: dict[str, list[dict[str, object]]] = {}
        for node in snapshot.nodes:
            if node.node_type.value not in _ALLOWED_NODE_LABELS:
                raise ValidationError(message=f"Disallowed node label: {node.node_type.value}")
            nodes_by_type.setdefault(node.node_type.value, []).append(
                {
                    "node_id": node.node_id,
                    "node_type": node.node_type.value,
                    "semantic_type": node.semantic_type or "",
                    "name": node.name,
                    "description": node.description,
                    "learner_id": str(node.learner_id),
                    "goal_id": str(node.goal_id),
                    "source_evidence_ids": node.source_evidence_ids,
                    "validation_status": node.validation_status.value,
                    "graph_version": node.graph_version,
                }
            )

        edges_by_type: dict[str, list[dict[str, object]]] = {}
        for edge in snapshot.edges:
            if edge.relationship_type.value not in _ALLOWED_REL_TYPES:
                raise ValidationError(
                    message=f"Disallowed relationship type: {edge.relationship_type.value}"
                )
            edges_by_type.setdefault(edge.relationship_type.value, []).append(
                {
                    "relationship_id": edge.relationship_id,
                    "source_node_id": edge.source_node_id,
                    "target_node_id": edge.target_node_id,
                    "prerequisite_type": (
                        edge.prerequisite_type.value if edge.prerequisite_type else ""
                    ),
                    "source_evidence_ids": edge.source_evidence_ids,
                    "validation_status": edge.validation_status.value,
                    "graph_version": edge.graph_version,
                }
            )

        async with self._driver.session(database=self._database) as session:
            for label, rows in nodes_by_type.items():
                query = (
                    "UNWIND $rows AS row "
                    f"MERGE (n:HVNode:{label} {{node_id: row.node_id}}) "
                    "SET n.node_type = row.node_type, "
                    "    n.semantic_type = row.semantic_type, "
                    "    n.name = row.name, "
                    "    n.description = row.description, "
                    "    n.learner_id = row.learner_id, "
                    "    n.goal_id = row.goal_id, "
                    "    n.source_evidence_ids = row.source_evidence_ids, "
                    "    n.validation_status = row.validation_status, "
                    "    n.graph_version = row.graph_version"
                )
                await session.run(query, rows=rows)

            for rel_type, rows in edges_by_type.items():
                query = (
                    "UNWIND $rows AS row "
                    "MATCH (a:HVNode {node_id: row.source_node_id}) "
                    "MATCH (b:HVNode {node_id: row.target_node_id}) "
                    f"MERGE (a)-[r:{rel_type} {{relationship_id: row.relationship_id}}]->(b) "
                    "SET r.prerequisite_type = row.prerequisite_type, "
                    "    r.source_evidence_ids = row.source_evidence_ids, "
                    "    r.validation_status = row.validation_status, "
                    "    r.graph_version = row.graph_version"
                )
                await session.run(query, rows=rows)

        return len(snapshot.nodes), len(snapshot.edges)

    async def count_goal_graph(self, learner_id: uuid.UUID, goal_id: uuid.UUID) -> tuple[int, int]:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Count `:HVNode` nodes and outgoing relationships scoped strictly to
               `learner_id` and `goal_id`.

        Output:
            tuple[int, int]:
                `(node_count, relationship_count)`.

        Edge Cases Considered:
            - Returns `(0, 0)` cleanly when no graph exists yet.
        """
        async with self._driver.session(database=self._database) as session:
            n_res = await session.run(
                "MATCH (n:HVNode {learner_id: $lid, goal_id: $gid}) RETURN count(n) AS cnt",
                lid=str(learner_id),
                gid=str(goal_id),
            )
            n_rec = await n_res.single()
            e_res = await session.run(
                "MATCH (n:HVNode {learner_id: $lid, goal_id: $gid})-[r]->() "
                "RETURN count(r) AS cnt",
                lid=str(learner_id),
                gid=str(goal_id),
            )
            e_rec = await e_res.single()
            return (int(n_rec["cnt"]) if n_rec else 0, int(e_rec["cnt"]) if e_rec else 0)

    async def delete_goal_graph(self, learner_id: uuid.UUID, goal_id: uuid.UUID) -> None:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Run `DETACH DELETE` strictly scoped to `(learner_id, goal_id)`.

        Output:
            None: Deletes all nodes and edges for that learner goal.

        Edge Cases Considered:
            - Never touches any other learner's or goal's subgraph.
        """
        async with self._driver.session(database=self._database) as session:
            await session.run(
                "MATCH (n:HVNode {learner_id: $lid, goal_id: $gid}) DETACH DELETE n",
                lid=str(learner_id),
                gid=str(goal_id),
            )


def sanitize_cypher_nodes_and_edges(
    nodes: list[GraphNode],
    edges: list[GraphEdge],
) -> tuple[list[GraphNode], list[GraphEdge]]:
    """
    Input:
        nodes (list[GraphNode]):
            Candidate graph nodes.
        edges (list[GraphEdge]):
            Candidate graph edges.

    Processing:
        1. Collect valid `node_id`s.
        2. Filter out any edge whose source or target node ID does not exist.

    Output:
        tuple[list[GraphNode], list[GraphEdge]]:
            `(nodes, valid_edges)` with no dangling endpoints.

    Edge Cases Considered:
        - Prevents orphan/dangling edges from entering Neo4j persistence.
    """
    valid_ids = {n.node_id for n in nodes}
    valid_edges = [
        e for e in edges if e.source_node_id in valid_ids and e.target_node_id in valid_ids
    ]
    return nodes, valid_edges
