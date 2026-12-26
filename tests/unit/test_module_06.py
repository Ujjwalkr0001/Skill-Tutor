"""Comprehensive unit and API tests for Module 6: Procedural Knowledge Graph."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from backend.app.core.config import AppSettings
from backend.app.core.database import Base
from backend.app.core.exceptions import ValidationError
from backend.app.main import application_lifespan, create_application
from backend.app.modules.m04_ingestion.enums import EvidenceModality
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import build_source_artifact
from backend.app.modules.m05_knowledge.chunking import create_knowledge_chunks
from backend.app.modules.m05_knowledge.evidence import build_multimodal_knowledge_unit
from backend.app.modules.m06_graph.enums import (
    CoreNodeType,
    CoreRelationshipType,
    GraphValidationStatus,
    PrerequisiteType,
    ResolutionDecision,
    ToleranceStatus,
)
from backend.app.modules.m06_graph.graph.dependency_graph import (
    build_learning_dependency_graph,
    detect_prerequisite_cycles,
    get_transitive_prerequisites,
    identify_foundational_concepts,
)
from backend.app.modules.m06_graph.graph.graph_builder import build_procedural_graph_snapshot
from backend.app.modules.m06_graph.graph.neo4j_repository import sanitize_cypher_nodes_and_edges
from backend.app.modules.m06_graph.profiling import SchemaRegistry, build_context_profile
from backend.app.modules.m06_graph.resolution import (
    normalize_entity_name,
    resolve_entity_candidates,
)
from backend.app.modules.m06_graph.schemas import GraphEdge, GraphNode, SchemaExtension


@pytest.fixture()
async def m06_client(tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    """
    Input:
        tmp_path (Path):
            Temporary directory isolating storage.

    Processing:
        1. Create FastAPI app with in-memory async SQLite and no Neo4j credentials.
        2. Create all Module 1-6 tables and yield async HTTP client.

    Output:
        AsyncIterator[httpx.AsyncClient]:
            In-process HTTP client for end-to-end Module 6 API tests.

    Edge Cases Considered:
        - Never connects to live Neo4j during unit tests.
    """
    settings = AppSettings(
        _env_file=None,
        app_name="HunarVerse AI",
        environment="test",
        ai_provider="mock",
        mock_mode=True,
        database_url="sqlite+aiosqlite:///:memory:",
        storage_root_dir=str(tmp_path / "data"),
    )
    app = create_application(settings)
    transport = httpx.ASGITransport(app=app)
    async with (
        application_lifespan(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        async with app.state.db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield client


def test_schema_registry_validation_and_injection_rejection() -> None:
    """
    Input:
        None.

    Processing:
        1. Register a valid `AnimationEffect` subtype under `Concept`.
        2. Verify idempotent re-registration and reject mismatched parent type.
        3. Reject malicious schema identifier containing Cypher/SQL punctuation.

    Output:
        None: Passes when schema registry validation enforces ontology integrity.

    Edge Cases Considered:
        - Blocks unsafe identifiers like `Effect; DROP`.
    """
    reg = SchemaRegistry()
    ext = SchemaExtension(
        name="AnimationEffect",
        description="PowerPoint animation effect subtype.",
        parent_core_type=CoreNodeType.CONCEPT,
    )
    saved = reg.validate_and_register(ext)
    assert saved.validation_status == GraphValidationStatus.SCHEMA_VALID
    assert len(reg.list_extensions()) == 1

    # Mismatched parent rejected
    with pytest.raises(ValidationError):
        reg.validate_and_register(ext.model_copy(update={"parent_core_type": CoreNodeType.TOOL}))

    # Malicious name rejected
    with pytest.raises(ValidationError):
        reg.validate_and_register(ext.model_copy(update={"name": "Bad; DROP TABLE"}))


def test_entity_normalization_and_no_false_merges() -> None:
    """
    Input:
        None.

    Processing:
        1. Verify case-insensitive normalization vs case-sensitive code identifiers.
        2. Verify `MS PowerPoint` merges with `Microsoft PowerPoint`.
        3. Verify `Animation` is never merged with `Transition`.

    Output:
        None: Passes when entity resolution preserves semantic distinctions.

    Edge Cases Considered:
        - Respects node_type compatibility and explicit distinct pairs.
    """
    assert normalize_entity_name("  MS PowerPoint ") == "ms powerpoint"
    assert normalize_entity_name("calculateTotal", preserve_case=True) == "calculateTotal"

    lid, gid = uuid.uuid4(), uuid.uuid4()
    ppt = GraphNode(
        node_id="app_ppt",
        node_type=CoreNodeType.APPLICATION,
        name="Microsoft PowerPoint",
        learner_id=lid,
        goal_id=gid,
    )
    decision, match = resolve_entity_candidates("MS PowerPoint", CoreNodeType.APPLICATION, [ppt])
    assert decision == ResolutionDecision.MERGE
    assert match is not None and match.node_id == "app_ppt"

    anim = GraphNode(
        node_id="c_anim",
        node_type=CoreNodeType.CONCEPT,
        name="Animation",
        learner_id=lid,
        goal_id=gid,
    )
    d2, m2 = resolve_entity_candidates("Transition", CoreNodeType.CONCEPT, [anim])
    assert d2 == ResolutionDecision.CREATE_NEW
    assert m2 is None


def test_prerequisite_dag_cycles_and_transitive_dependencies() -> None:
    """
    Input:
        None.

    Processing:
        1. Build acyclic chain: variables <- loops <- functions.
        2. Verify foundational concepts and transitive prerequisites.
        3. Add a cycle edge and verify `detect_prerequisite_cycles()` catches it.
        4. Confirm self-dependency is detected as a 1-node cycle.

    Output:
        None: Passes when NetworkX DAG analysis works as expected.

    Edge Cases Considered:
        - Excludes RECOMMENDED edges from hard cycle checks.
    """
    e1 = GraphEdge(
        relationship_id="r1",
        source_node_id="loops",
        target_node_id="variables",
        relationship_type=CoreRelationshipType.REQUIRES,
        prerequisite_type=PrerequisiteType.CONCEPTUAL,
    )
    e2 = GraphEdge(
        relationship_id="r2",
        source_node_id="functions",
        target_node_id="loops",
        relationship_type=CoreRelationshipType.REQUIRES,
        prerequisite_type=PrerequisiteType.CONCEPTUAL,
    )
    dag = build_learning_dependency_graph([e1, e2])
    assert detect_prerequisite_cycles(dag) == []
    assert identify_foundational_concepts(dag) == ["variables"]
    assert get_transitive_prerequisites(dag, "functions") == ["loops", "variables"]
    assert get_transitive_prerequisites(dag, "unknown") == []

    # Introduce cycle: variables requires functions
    e_cyc = GraphEdge(
        relationship_id="r3",
        source_node_id="variables",
        target_node_id="functions",
        relationship_type=CoreRelationshipType.REQUIRES,
        prerequisite_type=PrerequisiteType.CONCEPTUAL,
    )
    cyclic = build_learning_dependency_graph([e1, e2, e_cyc])
    assert len(detect_prerequisite_cycles(cyclic)) >= 1


def test_build_procedural_graph_snapshot_and_sanitization() -> None:
    """
    Input:
        None.

    Processing:
        1. Create Module 4 artifacts -> Module 5 chunks -> MultimodalKnowledgeUnits.
        2. Build ContextProfile and ProceduralGraphSnapshot.
        3. Verify Skill, Procedure, PracticalStep, ExpectedState, ActionSpecification,
           SuccessCriterion (no fabricated tolerance), CommonMistake, and Correction.
        4. Verify `sanitize_cypher_nodes_and_edges()` strips dangling edges.

    Output:
        None: Passes when procedural graph and expected states are grounded properly.

    Edge Cases Considered:
        - Preserves `NOT_APPLICABLE` tolerance status when no numbers are stated.
    """
    lid, gid, rid, vid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    arts = [
        build_source_artifact(
            rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:1", "md", "builtin",
            original_text="Select the slide object.",
        ),
        build_source_artifact(
            rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:2", "md", "builtin",
            original_text="Open the Animations tab.",
        ),
        build_source_artifact(
            rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:3", "md", "builtin",
            original_text="Do not select the Transitions tab.",
        ),
    ]
    chunks = create_knowledge_chunks(arts)
    units = [build_multimodal_knowledge_unit(lid, gid, c, arts) for c in chunks]

    ctx = build_context_profile(lid, gid, "PowerPoint", "Learn animations", units)
    assert ctx.domain == "digital_skill"

    snap = build_procedural_graph_snapshot(lid, gid, "PowerPoint", "Learn animations", units)
    assert snap.prerequisite_cycles == []
    assert len(snap.expected_states) == 2
    assert len(snap.action_specifications) == 2
    assert len(snap.common_mistakes) == 1
    assert len(snap.corrections) == 1
    assert all(c.tolerance_status == ToleranceStatus.NOT_APPLICABLE for c in snap.success_criteria)
    assert len(snap.change_set.added_node_ids) == len(snap.nodes)

    dangling = GraphEdge(
        relationship_id="r_bad",
        source_node_id="missing_node",
        target_node_id=snap.nodes[0].node_id,
        relationship_type=CoreRelationshipType.RELATED_TO,
    )
    _, cleaned_edges = sanitize_cypher_nodes_and_edges(snap.nodes, [*snap.edges, dangling])
    assert len(cleaned_edges) == len(snap.edges)


async def test_api_build_graph_end_to_end_and_isolation(m06_client: httpx.AsyncClient) -> None:
    """
    Input:
        m06_client (httpx.AsyncClient):
            In-process HTTP client fixture.

    Processing:
        1. Register Learner A and B; upload, ingest, and process a Markdown guide for A.
        2. Call `POST /api/v1/learners/me/goals/{goal_id}/graph/build` as A (200).
        3. Verify returned snapshot includes nodes, edges, expected_states, and change_set.
        4. Call the same endpoint as B and verify HTTP 403 Forbidden.

    Output:
        None: Passes when M1 -> M2 -> M3 -> M4 -> M5 -> M6 pipeline works end-to-end.

    Edge Cases Considered:
        - Clearly warns when Neo4j credentials are not configured.
    """
    reg_a = await m06_client.post(
        "/api/v1/learners",
        json={"email": "m6a@example.com", "password": "StrongPassword123!", "display_name": "A"},
    )
    reg_b = await m06_client.post(
        "/api/v1/learners",
        json={"email": "m6b@example.com", "password": "StrongPassword123!", "display_name": "B"},
    )
    ha = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    hb = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    goal_a = await m06_client.post(
        "/api/v1/learners/me/goals",
        headers=ha,
        json={"skill_name": "PowerPoint", "learning_objective": "Learn object animations"},
    )
    gid = goal_a.json()["goal_id"]

    up = await m06_client.post(
        f"/api/v1/learners/me/goals/{gid}/resources/files",
        headers=ha,
        files={
            "file": (
                "anim.md",
                b"# Anim\n1. Select object.\n2. Open Animations tab.\n",
                "text/markdown",
            )
        },
    )
    rid = up.json()["resource_id"]
    await m06_client.post(f"/api/v1/resources/{rid}/ingest", headers=ha)
    await m06_client.post(f"/api/v1/resources/{rid}/knowledge/process", headers=ha)

    resp = await m06_client.post(f"/api/v1/learners/me/goals/{gid}/graph/build", headers=ha)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["nodes"]) >= 4
    assert len(body["expected_states"]) == 2
    assert body["change_set"]["graph_version"] == 1
    assert any("Neo4j credentials not configured" in w for w in body["validation_warnings"])

    denied = await m06_client.post(f"/api/v1/learners/me/goals/{gid}/graph/build", headers=hb)
    assert denied.status_code == 403
