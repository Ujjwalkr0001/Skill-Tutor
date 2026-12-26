"""Live Neo4j AuraDB / Community integration tests for Module 6."""

from __future__ import annotations

import uuid

import pytest
from backend.app.core.config import get_settings
from backend.app.modules.m04_ingestion.enums import EvidenceModality
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import build_source_artifact
from backend.app.modules.m05_knowledge.chunking import create_knowledge_chunks
from backend.app.modules.m05_knowledge.evidence import build_multimodal_knowledge_unit
from backend.app.modules.m06_graph.graph.graph_builder import build_procedural_graph_snapshot
from backend.app.modules.m06_graph.graph.neo4j_repository import (
    Neo4jGraphRepository,
    create_neo4j_driver,
)


async def test_live_neo4j_constraints_batch_persist_and_isolation() -> None:
    """
    Input:
        None.

    Processing:
        1. Load Neo4j settings from `.env`; skip cleanly only if unconfigured.
        2. Verify connectivity, initialize uniqueness constraints, persist a real
           ProceduralGraphSnapshot via batch `UNWIND`, verify node/edge counts,
           and delete the isolated test subgraph on teardown.

    Output:
        None: Passes when real Neo4j Aura/Community persistence succeeds.

    Edge Cases Considered:
        - Cleans up only the synthetic `(learner_id, goal_id)` test subgraph.
    """
    settings = get_settings()
    if not settings.neo4j_uri or not settings.neo4j_username or settings.neo4j_password is None:
        pytest.skip("NEO4J_URI/NEO4J_USERNAME/NEO4J_PASSWORD not configured in .env.")

    driver = create_neo4j_driver(settings)
    repo = Neo4jGraphRepository(driver, database=settings.neo4j_database)
    lid, gid, rid, vid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    try:
        assert await repo.verify_connectivity() is True
        await repo.initialize_constraints()

        arts = [
            build_source_artifact(
                rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:1", "md", "b",
                original_text="Open Excel workbook.",
            ),
            build_source_artifact(
                rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:2", "md", "b",
                original_text="Enter =SUM(A1:A10) formula.",
            ),
        ]
        units = [
            build_multimodal_knowledge_unit(lid, gid, c, arts)
            for c in create_knowledge_chunks(arts)
        ]
        snap = build_procedural_graph_snapshot(lid, gid, "Excel", "Calculate sums", units)

        n_persisted, e_persisted = await repo.persist_snapshot(snap)
        assert n_persisted == len(snap.nodes)
        assert e_persisted == len(snap.edges)

        n_cnt, e_cnt = await repo.count_goal_graph(lid, gid)
        assert n_cnt == len(snap.nodes)
        assert e_cnt == len(snap.edges)
    finally:
        await repo.delete_goal_graph(lid, gid)
        await driver.close()
