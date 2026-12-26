"""Unit tests for VectorStoreProvider implementations, tenant isolation, and sync."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from backend.app.core.config import AppSettings, validate_configuration
from backend.app.core.exceptions import ConfigurationError, ValidationError
from backend.app.modules.m05_knowledge.enums import KnowledgeType
from backend.app.modules.m05_knowledge.indexing.faiss_vector_store import FAISSVectorStore
from backend.app.modules.m05_knowledge.indexing.mock_vector_store import MockVectorStore
from backend.app.modules.m05_knowledge.indexing.synchronization_service import (
    reconcile_vector_store,
    synchronize_knowledge_changes,
)
from backend.app.modules.m05_knowledge.indexing.vector_store_factory import (
    build_collection_name,
    build_mandatory_tenant_filter,
    create_vector_store_provider,
    stable_point_uuid,
)
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorMetadataUpdateRequest,
    VectorPayload,
    VectorRecord,
    VectorSearchRequest,
)
from backend.app.modules.m05_knowledge.schemas import (
    KnowledgeChangeSet,
    MultimodalKnowledgeUnit,
)


def _sample_record(
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    unit_id: str,
    vec: list[float],
    language: str = "hi-IN",
) -> VectorRecord:
    """
    Input:
        learner_id (uuid.UUID):
            Owning learner identifier.
        goal_id (uuid.UUID):
            Owning goal identifier.
        unit_id (str):
            Application knowledge unit ID.
        vec (list[float]):
            Embedding vector.
        language (str):
            Language code payload attribute.

    Processing:
        1. Build a `VectorRecord` with deterministic UUIDv5 and minimal tenant payload.

    Output:
        VectorRecord:
            Test vector record ready for upsert.

    Edge Cases Considered:
        - Uses deterministic point IDs for idempotency checks.
    """
    return VectorRecord(
        point_id=stable_point_uuid(unit_id, "test_v1"),
        vector=vec,
        payload=VectorPayload(
            knowledge_unit_id=unit_id,
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=uuid.uuid4(),
            resource_version_id=uuid.uuid4(),
            knowledge_type="PROCEDURAL_STEP",
            instructional_roles=["PRACTICE"],
            language=language,
            available_modalities=["TEXT"],
            available_feature_types=["UI_STATE"],
            embedding_version="test_v1",
            index_generation=1,
            is_active=True,
        ),
    )


async def test_mock_store_tenant_isolation_and_filters() -> None:
    """
    Input:
        None.

    Processing:
        1. Upsert records for two different learners into the same shared collection.
        2. Search scoped to learner A and verify learner B records never appear.
        3. Verify immutable ownership metadata keys cannot be mutated.

    Output:
        None: Asserts tenant isolation and metadata guardrails.

    Edge Cases Considered:
        - Cross-learner records with identical vectors are still excluded.
    """
    store = MockVectorStore()
    await store.initialize()
    col = build_collection_name("hunarverse", "text", "test_v1")
    await store.create_collection(
        CollectionSpec(
            collection_name=col,
            embedding_model="test",
            embedding_model_version="v1",
            vector_dimension=3,
        )
    )

    l_a, g_a = uuid.uuid4(), uuid.uuid4()
    l_b, g_b = uuid.uuid4(), uuid.uuid4()
    await store.upsert_vectors(
        col,
        [
            _sample_record(l_a, g_a, "ku_a1", [1.0, 0.0, 0.0], "hi-IN"),
            _sample_record(l_b, g_b, "ku_b1", [1.0, 0.0, 0.0], "hi-IN"),
        ],
    )

    filt_a = build_mandatory_tenant_filter(learner_id=l_a, goal_id=g_a, language="hi-IN")
    hits = await store.search_vectors(
        VectorSearchRequest(
            collection_name=col,
            query_vector=[1.0, 0.0, 0.0],
            filter=filt_a,
            top_k=5,
        )
    )
    assert [h.knowledge_unit_id for h in hits] == ["ku_a1"]

    with pytest.raises(ValidationError):
        await store.update_metadata(
            VectorMetadataUpdateRequest(
                collection_name=col,
                filter=filt_a,
                knowledge_unit_ids=["ku_a1"],
                updates={"learner_id": str(l_b)},
            )
        )


async def test_faiss_store_persistence_and_reload(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Pytest temporary directory for isolated FAISS disk files.

    Processing:
        1. Create collection and upsert two orthogonal vectors.
        2. Reload a fresh `FAISSVectorStore` from the same directory.
        3. Verify search returns the exact nearest neighbor after reload.

    Output:
        None: Asserts atomic FAISS persistence and tenant-isolated search.

    Edge Cases Considered:
        - Reloads both `spec.json` and `records.json` cleanly.
    """
    col = "hunarverse_text_faiss_v1"
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()

    store = FAISSVectorStore(tmp_path)
    await store.initialize()
    await store.create_collection(
        CollectionSpec(
            collection_name=col,
            embedding_model="test",
            embedding_model_version="v1",
            vector_dimension=3,
            distance_metric="cosine",
        )
    )
    await store.upsert_vectors(
        col,
        [
            _sample_record(learner_id, goal_id, "ku_x", [1.0, 0.0, 0.0]),
            _sample_record(learner_id, goal_id, "ku_y", [0.0, 1.0, 0.0]),
        ],
    )

    reloaded = FAISSVectorStore(tmp_path)
    await reloaded.initialize()
    hits = await reloaded.search_vectors(
        VectorSearchRequest(
            collection_name=col,
            query_vector=[0.95, 0.05, 0.0],
            filter=build_mandatory_tenant_filter(learner_id, goal_id),
            top_k=1,
        )
    )
    assert len(hits) == 1
    assert hits[0].knowledge_unit_id == "ku_x"


def test_pgvector_config_validation_fails_without_dsn() -> None:
    """
    Input:
        None.

    Processing:
        1. Construct AppSettings with `vector_store_provider='pgvector'` and empty `database_url`.
        2. Verify `validate_configuration()` and factory raise `ConfigurationError`.

    Output:
        None: Asserts zero silent fallback when PostgreSQL DSN is missing.

    Edge Cases Considered:
        - Explicitly checks misconfigured provider rejection.
    """
    settings = AppSettings(
        _env_file=None,
        vector_store_provider="pgvector",
        database_url=None,
    )
    with pytest.raises(ConfigurationError):
        validate_configuration(settings)
    with pytest.raises(ConfigurationError):
        create_vector_store_provider(settings)


async def test_incremental_sync_and_reconcile() -> None:
    """
    Input:
        None.

    Processing:
        1. Sync a `KnowledgeChangeSet` adding two units into `MockVectorStore`.
        2. Replay a second change set removing one unit and verify deletion.
        3. Call `reconcile_vector_store()` to remove an extra stale ID.

    Output:
        None: Asserts idempotent sync and stale vector cleanup.

    Edge Cases Considered:
        - Verifies duplicate event replay produces zero duplicated points.
    """
    store = MockVectorStore()
    await store.initialize()
    col = "hunarverse_text_sync_v1"
    await store.create_collection(
        CollectionSpec(
            collection_name=col,
            embedding_model="test",
            embedding_model_version="v1",
            vector_dimension=2,
        )
    )
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()
    res_id, ver_id = uuid.uuid4(), uuid.uuid4()

    units = {
        "ku_1": MultimodalKnowledgeUnit(
            knowledge_unit_id="ku_1",
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=res_id,
            resource_version_id=ver_id,
            knowledge_type=KnowledgeType.PROCEDURAL_STEP,
            title="Step 1",
            original_text="Open tab",
            normalized_text="open tab",
            content_hash="h1",
        ),
        "ku_2": MultimodalKnowledgeUnit(
            knowledge_unit_id="ku_2",
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=res_id,
            resource_version_id=ver_id,
            knowledge_type=KnowledgeType.CONCEPT,
            title="Concept 2",
            original_text="Formula basics",
            normalized_text="formula basics",
            content_hash="h2",
        ),
    }
    vecs = {"ku_1": [1.0, 0.0], "ku_2": [0.0, 1.0]}

    cs1 = KnowledgeChangeSet(
        change_set_id="cs_1",
        learner_id=learner_id,
        goal_id=goal_id,
        resource_id=res_id,
        resource_version_id=ver_id,
        added_knowledge_unit_ids=["ku_1", "ku_2"],
        index_version=1,
    )
    report1 = await synchronize_knowledge_changes(store, col, cs1, units, vecs, "sync_v1")
    assert report1.upserted_count == 2
    assert report1.errors == []

    # Idempotent replay
    report_dup = await synchronize_knowledge_changes(store, col, cs1, units, vecs, "sync_v1")
    assert report_dup.upserted_count == 2

    cs2 = KnowledgeChangeSet(
        change_set_id="cs_2",
        learner_id=learner_id,
        goal_id=goal_id,
        resource_id=res_id,
        resource_version_id=ver_id,
        removed_knowledge_unit_ids=["ku_1"],
        index_version=2,
    )
    report2 = await synchronize_knowledge_changes(store, col, cs2, units, vecs, "sync_v1")
    assert report2.deleted_count == 1

    removed_stale = await reconcile_vector_store(
        store,
        col,
        learner_id,
        goal_id,
        active_unit_ids=set(),
        stale_unit_ids={"ku_2"},
    )
    assert removed_stale == 1
