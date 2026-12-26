"""Comprehensive unit and API tests for Module 5: Knowledge Processing & FAISS Indexing."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import numpy as np
import pytest
from backend.app.core.config import AppSettings
from backend.app.core.database import Base
from backend.app.core.exceptions import ValidationError
from backend.app.main import application_lifespan, create_application
from backend.app.modules.m04_ingestion.enums import EvidenceModality
from backend.app.modules.m04_ingestion.evidence.quality_analyzer import build_source_artifact
from backend.app.modules.m05_knowledge.chunking import (
    create_knowledge_chunks,
    detect_semantic_boundaries,
)
from backend.app.modules.m05_knowledge.embeddings import (
    DeterministicEmbeddingService,
    normalize_embeddings,
)
from backend.app.modules.m05_knowledge.enums import (
    CoverageStatus,
    KnowledgeRelationshipType,
    KnowledgeType,
)
from backend.app.modules.m05_knowledge.evidence import build_multimodal_knowledge_unit
from backend.app.modules.m05_knowledge.indexing import (
    build_and_publish_faiss_index,
    search_faiss_index,
)
from backend.app.modules.m05_knowledge.normalization import normalize_text
from backend.app.modules.m05_knowledge.quality import (
    analyze_knowledge_coverage,
    detect_exact_duplicates,
    detect_potential_contradictions,
)


@pytest.fixture()
async def m05_client(tmp_path: Path) -> AsyncIterator[tuple[httpx.AsyncClient, Path]]:
    """
    Input:
        tmp_path (Path):
            Temporary directory isolating FAISS indexes and uploads.

    Processing:
        1. Configure AppSettings with in-memory async SQLite and temp storage root.
        2. Create all Module 1-5 tables from `Base.metadata`.
        3. Yield `(client, storage_root)`.

    Output:
        AsyncIterator[tuple[httpx.AsyncClient, Path]]:
            Isolated HTTP test client and temporary storage root.

    Edge Cases Considered:
        - Cleans up all test artifacts inside `tmp_path`.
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
        yield client, tmp_path / "data"


def test_normalization_preserves_negations_formulas_and_hindi() -> None:
    """
    Input:
        None.

    Processing:
        1. Normalize English text with negation and spreadsheet formula.
        2. Normalize mixed Hindi/English text.
        3. Verify empty text returns an empty string.

    Output:
        None: Passes when negations, formulas, and Unicode text survive intact.

    Edge Cases Considered:
        - Never strips `Do not` or `=SUM(A1:A10)`.
    """
    text = "  Do not   select Transitions.\r\nUse   =SUM(A1:A10)  in cell B11.  "
    norm = normalize_text(text)
    assert "Do not select Transitions." in norm
    assert "=SUM(A1:A10)" in norm

    hi = normalize_text("Animation   lagane ke लिए Animations tab kholen।")
    assert "Animations tab" in hi
    assert "लिए" in hi
    assert normalize_text("") == ""


def test_embedding_normalization_validation_and_cache() -> None:
    """
    Input:
        None.

    Processing:
        1. Normalize a valid 2D float matrix and verify unit L2 norms.
        2. Reject 1D arrays, zero-norm rows, and NaN values.
        3. Verify `DeterministicEmbeddingService` caches repeated inputs.

    Output:
        None: Passes when validation and caching behave properly.

    Edge Cases Considered:
        - Tests empty input list and zero-norm rejection.
    """
    arr = np.array([[3.0, 4.0], [1.0, 0.0]], dtype=np.float32)
    normed = normalize_embeddings(arr)
    assert np.allclose(np.linalg.norm(normed, axis=1), 1.0)

    assert normalize_embeddings(np.empty((0, 0), dtype=np.float32)).size == 0
    with pytest.raises(ValidationError):
        normalize_embeddings(np.array([1.0, 2.0]))
    with pytest.raises(ValidationError):
        normalize_embeddings(np.array([[0.0, 0.0]]))
    with pytest.raises(ValidationError):
        normalize_embeddings(np.array([[float("nan"), 1.0]]))

    svc = DeterministicEmbeddingService(dimension=16)
    v1 = svc.generate_embeddings(["open animations tab"])
    v2 = svc.generate_embeddings(["open animations tab"])
    assert np.allclose(v1, v2)
    assert svc.cache_hits == 1
    assert svc.generate_embeddings([]).shape == (0, 16)


def test_chunking_duplicates_contradictions_and_coverage() -> None:
    """
    Input:
        None.

    Processing:
        1. Create procedure-aware chunks from Module 4 artifacts and check linkage.
        2. Build MultimodalKnowledgeUnits and detect exact duplicates.
        3. Detect candidate contradictions from negation and numeric differences.
        4. Verify semantic boundary detection and preliminary coverage report.

    Output:
        None: Passes when chunking, dedup, contradiction, and coverage checks succeed.

    Edge Cases Considered:
        - Preserves conflicting statements without overwriting either unit.
    """
    rid, vid, lid, gid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    a1 = build_source_artifact(
        rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:1", "md", "builtin",
        original_text="Set animation duration to 2 seconds.",
    )
    a2 = build_source_artifact(
        rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:2", "md", "builtin",
        original_text="Set animation duration to 5 seconds.",
    )
    a3 = build_source_artifact(
        rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:3", "md", "builtin",
        original_text="Do not open the Transitions tab.",
    )
    a4 = build_source_artifact(
        rid, vid, lid, gid, "markdown_step", EvidenceModality.TEXT, "step:4", "md", "builtin",
        original_text="Open the Transitions tab.",
    )
    chunks = create_knowledge_chunks([a1, a2, a3, a4])
    assert len(chunks) == 4
    assert chunks[0].next_chunk_id == chunks[1].chunk_id
    assert chunks[1].previous_chunk_id == chunks[0].chunk_id
    assert chunks[2].chunk_type == KnowledgeType.SAFETY_WARNING

    units = [
        build_multimodal_knowledge_unit(lid, gid, c, [a1, a2, a3, a4]) for c in chunks
    ]
    dups = detect_exact_duplicates(
        [units[0]],
        [units[0].model_copy(update={"knowledge_unit_id": "ku_old"})],
    )
    assert len(dups) == 1
    assert dups[0].relationship_type == KnowledgeRelationshipType.EQUIVALENT

    embedder = DeterministicEmbeddingService(dimension=32)
    vecs = embedder.generate_embeddings([u.normalized_text for u in units])
    contras = detect_potential_contradictions(units, vecs, similarity_threshold=0.1)
    assert any(
        c.relationship_type == KnowledgeRelationshipType.POTENTIAL_CONTRADICTION for c in contras
    )

    # Orthogonal vectors produce boundary
    ortho = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    assert detect_semantic_boundaries(ortho, similarity_threshold=0.5) == [1]

    cov = analyze_knowledge_coverage(gid, units)
    assert cov.total_units == 4
    assert cov.coverage_status == CoverageStatus.PARTIAL
    assert analyze_knowledge_coverage(gid, []).coverage_status == CoverageStatus.INSUFFICIENT


def test_faiss_publish_search_and_checksum_validation(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Temporary directory for FAISS index files.

    Processing:
        1. Build and atomically publish a FAISS `IndexFlatIP` index.
        2. Query the index and verify the closest unit ranks first.
        3. Corrupt the index file on disk and verify checksum check rejects it.

    Output:
        None: Passes when FAISS persistence, search, and corruption detection work.

    Edge Cases Considered:
        - Detects corrupted index files cleanly via SHA-256 manifest checksum.
    """
    lid, gid = uuid.uuid4(), uuid.uuid4()
    embedder = DeterministicEmbeddingService(dimension=32)
    unit_ids = ["ku_excel", "ku_embroidery"]
    texts = ["excel sum formula spreadsheet cells", "embroidery needle fabric stitch"]
    vecs = embedder.generate_embeddings(texts)

    manifest = build_and_publish_faiss_index(
        root_dir=tmp_path,
        learner_id=lid,
        goal_id=gid,
        unit_ids=unit_ids,
        vectors=vecs,
        embedding_model=embedder.model_name,
        embedding_model_version=embedder.model_version,
        generation=1,
    )
    assert manifest.vector_count == 2

    q_vec = embedder.generate_embeddings(["excel formula"])
    hits = search_faiss_index(tmp_path, manifest, q_vec, top_k=2)
    assert hits[0][0] == "ku_excel"

    # Simulate index corruption
    idx_file = tmp_path / manifest.storage_key
    idx_file.write_bytes(b"corrupted")
    with pytest.raises(ValidationError, match="checksum"):
        search_faiss_index(tmp_path, manifest, q_vec, top_k=2)


async def test_api_end_to_end_incremental_knowledge_and_isolation(
    m05_client: tuple[httpx.AsyncClient, Path],
) -> None:
    """
    Input:
        m05_client (tuple[httpx.AsyncClient, Path]):
            Isolated test client and temporary storage root fixture.

    Processing:
        1. Register Learner A and Learner B.
        2. Upload & ingest Resource 1 (PowerPoint basics), process into Module 5 (gen 1).
        3. Upload & ingest Resource 2 (advanced animations), process incrementally (gen 2).
        4. Search as Learner A -> finds hits from gen 2.
        5. Verify Learner B cannot retrieve Learner A's unit or search A's goal (403/404).
        6. Fetch coverage report for Learner A's goal.

    Output:
        None: Passes when end-to-end incremental processing, search, and isolation work.

    Edge Cases Considered:
        - Preserves gen 1 knowledge units after incremental addition of Resource 2.
    """
    client, _ = m05_client
    reg_a = await client.post(
        "/api/v1/learners",
        json={"email": "m5a@example.com", "password": "StrongPassword123!", "display_name": "A"},
    )
    reg_b = await client.post(
        "/api/v1/learners",
        json={"email": "m5b@example.com", "password": "StrongPassword123!", "display_name": "B"},
    )
    headers_a = {"Authorization": f"Bearer {reg_a.json()['access_token']}"}
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}

    goal_a = await client.post(
        "/api/v1/learners/me/goals",
        headers=headers_a,
        json={"skill_name": "PowerPoint", "learning_objective": "Learn animations"},
    )
    gid = goal_a.json()["goal_id"]

    # Resource 1
    up1 = await client.post(
        f"/api/v1/learners/me/goals/{gid}/resources/files",
        headers=headers_a,
        files={"file": ("ppt1.md", b"# Basics\n1. Open Animations tab.\n", "text/markdown")},
    )
    rid1 = up1.json()["resource_id"]
    await client.post(f"/api/v1/resources/{rid1}/ingest", headers=headers_a)
    kp1 = await client.post(f"/api/v1/resources/{rid1}/knowledge/process", headers=headers_a)
    assert kp1.status_code == 200, kp1.text
    assert kp1.json()["index_generation"] == 1

    # Resource 2 (incremental)
    up2 = await client.post(
        f"/api/v1/learners/me/goals/{gid}/resources/files",
        headers=headers_a,
        files={
            "file": (
                "ppt2.md",
                b"# Advanced\n1. Set Fade duration to 2 seconds.\n",
                "text/markdown",
            )
        },
    )
    rid2 = up2.json()["resource_id"]
    await client.post(f"/api/v1/resources/{rid2}/ingest", headers=headers_a)
    kp2 = await client.post(f"/api/v1/resources/{rid2}/knowledge/process", headers=headers_a)
    assert kp2.status_code == 200
    assert kp2.json()["index_generation"] == 2

    # Search
    sr = await client.get(
        f"/api/v1/learners/me/goals/{gid}/knowledge/search",
        headers=headers_a,
        params={"q": "animations tab", "top_k": 5},
    )
    assert sr.status_code == 200
    hits = sr.json()
    assert len(hits) >= 2
    assert hits[0]["index_generation"] == 2
    unit_id = hits[0]["knowledge_unit"]["knowledge_unit_id"]

    # Isolation checks
    assert (await client.get(f"/api/v1/knowledge/{unit_id}", headers=headers_b)).status_code == 404
    assert (
        await client.get(
            f"/api/v1/learners/me/goals/{gid}/knowledge/search",
            headers=headers_b,
            params={"q": "animations"},
        )
    ).status_code == 403

    # Coverage report
    cov = await client.get(
        f"/api/v1/learners/me/goals/{gid}/knowledge/coverage", headers=headers_a
    )
    assert cov.status_code == 200
    assert cov.json()["total_units"] == 2
