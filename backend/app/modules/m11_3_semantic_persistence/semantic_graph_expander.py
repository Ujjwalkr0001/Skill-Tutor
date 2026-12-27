"""Bounded parameterized Neo4j GraphRAG expander with strict certifi TLS CA bundle."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field

from backend.app.modules.m11_3_semantic_persistence.config import Module113Config


def _ensure_strict_ca_bundle() -> None:
    """
    Input:
        None.

    Processing:
        1. If `SSL_CERT_FILE` is not already set, point it to `certifi.where()` so
           Windows OpenSSL has a valid CA bundle while keeping full TLS verification enabled.

    Output:
        None.

    Edge Cases Considered:
        - Never disables certificate verification, never overrides an explicit `SSL_CERT_FILE`.
    """
    if not os.getenv("SSL_CERT_FILE"):
        try:
            import certifi

            os.environ["SSL_CERT_FILE"] = certifi.where()
        except ImportError:
            pass


class GraphRAGExpansionResult(BaseModel):
    """Structured result from bounded Neo4j procedural graph expansion."""

    status: str
    nodes: list[dict[str, str]] = Field(default_factory=list)
    relationships: list[dict[str, str]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


def upsert_procedural_edge(
    config: Module113Config,
    learner_id: str,
    resource_id: str,
    resource_version: int,
    source_name: str,
    rel_type: str,
    target_name: str,
) -> bool:
    """
    Input:
        config (Module113Config): Neo4j connection settings.
        learner_id (str): Owning learner ID for isolation.
        resource_id (str): Source resource ID for provenance.
        resource_version (int): Source resource version.
        source_name (str): Source concept/step name.
        rel_type (str): Allowlisted relationship type (`PREREQUISITE_OF` / `NEXT_STEP` / etc.).
        target_name (str): Target concept/step name.

    Processing:
        1. Validate `rel_type` strictly against allowlist (prevent Cypher injection).
        2. Execute parameterized `MERGE` with learner & resource provenance properties.

    Output:
        bool: True on successful commit, False when credentials are missing.

    Edge Cases Considered:
        - Rejects unapproved relationship types cleanly.
    """
    if rel_type not in {"PREREQUISITE_OF", "NEXT_STEP", "SUPPORTED_BY"}:
        raise ValueError(f"Disallowed relationship type: {rel_type}")
    if not (config.neo4j_uri and config.neo4j_username and config.neo4j_password):
        return False
    _ensure_strict_ca_bundle()
    from neo4j import GraphDatabase

    cypher = (
        "MERGE (a:M113Concept {name: $src, learner_id: $lid}) "
        "ON CREATE SET a.resource_id = $rid, a.resource_version = $ver "
        "MERGE (b:M113Concept {name: $dst, learner_id: $lid}) "
        "ON CREATE SET b.resource_id = $rid, b.resource_version = $ver "
        f"MERGE (a)-[r:{rel_type}]->(b) "
        "SET r.learner_id = $lid, r.resource_id = $rid, r.resource_version = $ver"
    )
    with (
        GraphDatabase.driver(
            config.neo4j_uri, auth=(config.neo4j_username, config.neo4j_password)
        ) as driver,
        driver.session(database=config.neo4j_database) as session,
    ):
        session.run(
            cypher,
            src=source_name,
            dst=target_name,
            lid=learner_id,
            rid=resource_id,
            ver=resource_version,
        ).consume()
    return True


def delete_learner_test_nodes(config: Module113Config, learner_id: str) -> int:
    """
    Input:
        config (Module113Config): Neo4j connection settings.
        learner_id (str): Isolated test learner ID to remove.

    Processing:
        1. Delete only `M113Concept` nodes owned by `learner_id` (never touches other data).

    Output:
        int: Number of deleted nodes.

    Edge Cases Considered:
        - Strictly scoped to `M113Concept` + `learner_id`.
    """
    if not (config.neo4j_uri and config.neo4j_username and config.neo4j_password):
        return 0
    _ensure_strict_ca_bundle()
    from neo4j import GraphDatabase

    with (
        GraphDatabase.driver(
            config.neo4j_uri, auth=(config.neo4j_username, config.neo4j_password)
        ) as driver,
        driver.session(database=config.neo4j_database) as session,
    ):
        res = session.run(
            "MATCH (n:M113Concept {learner_id: $lid}) DETACH DELETE n RETURN count(n) AS c",
            lid=learner_id,
        ).single()
        return int(res["c"]) if res else 0


def expand_procedural_graph_bounded(
    config: Module113Config,
    seed_terms: list[str],
    learner_id: str,
) -> GraphRAGExpansionResult:
    """
    Input:
        config (Module113Config): Neo4j URI/credentials and hop/neighbor bounds.
        seed_terms (list[str]): Seed concept/skill names to match.
        learner_id (str): Authenticated learner scope.

    Processing:
        1. Return `DEGRADED_OFFLINE` immediately when credentials are missing.
        2. Ensure strict `certifi` CA bundle is available (full TLS verification stays ON).
        3. Run parameterized Cypher scoped to `learner_id` capped by `max_neighbors_per_node`.
        4. Return honest `DEGRADED_OFFLINE` if unreachable.

    Output:
        GraphRAGExpansionResult: Retrieved nodes/edges or explicit degraded status.

    Edge Cases Considered:
        - Never fabricates graph nodes or relationships when Neo4j is unreachable.
        - Uses parameterized Cypher strictly (zero string interpolation).
    """
    if not (config.neo4j_uri and config.neo4j_username and config.neo4j_password):
        return GraphRAGExpansionResult(
            status="DEGRADED_OFFLINE",
            limitations=["Neo4j credentials not configured."],
        )
    terms = [t.strip().lower() for t in seed_terms if t.strip()][:5]
    if not terms:
        return GraphRAGExpansionResult(
            status="SOURCE_EVIDENCE_UNAVAILABLE",
            limitations=["No seed terms provided for graph expansion."],
        )
    try:
        _ensure_strict_ca_bundle()
        from neo4j import GraphDatabase

        with (
            GraphDatabase.driver(
                config.neo4j_uri, auth=(config.neo4j_username, config.neo4j_password)
            ) as driver,
            driver.session(database=config.neo4j_database) as session,
        ):
            records = session.run(
                """
                MATCH (n)-[r]->(m)
                WHERE coalesce(n.learner_id, $lid) = $lid
                  AND any(t IN $terms WHERE toLower(coalesce(n.name, n.title, '')) CONTAINS t)
                RETURN coalesce(n.name, n.title, '') AS src,
                       type(r) AS rel,
                       coalesce(m.name, m.title, '') AS dst
                LIMIT $limit
                """,
                lid=learner_id,
                terms=terms,
                limit=config.max_neighbors_per_node,
            ).data()
        nodes: dict[str, dict[str, str]] = {}
        rels: list[dict[str, str]] = []
        for rec in records:
            src, rel, dst = str(rec["src"]), str(rec["rel"]), str(rec["dst"])
            if src:
                nodes[src] = {"id": src, "label": src}
            if dst:
                nodes[dst] = {"id": dst, "label": dst}
            rels.append({"source": src, "type": rel, "target": dst})
        return GraphRAGExpansionResult(
            status="FULLY_GROUNDED" if rels else "SOURCE_EVIDENCE_UNAVAILABLE",
            nodes=list(nodes.values()),
            relationships=rels,
        )
    except Exception as exc:
        return GraphRAGExpansionResult(
            status="DEGRADED_OFFLINE",
            limitations=[f"Neo4j unreachable/paused: {exc}"],
        )
