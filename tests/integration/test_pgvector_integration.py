"""Live Neon PostgreSQL pgvector 0.8.7 integration test (zero card, zero extra keys)."""

from __future__ import annotations

import uuid

import pytest
from backend.app.core.config import get_settings
from backend.app.modules.m05_knowledge.indexing.pgvector_store import PgVectorStore
from backend.app.modules.m05_knowledge.indexing.vector_store_factory import (
    build_mandatory_tenant_filter,
    stable_point_uuid,
)
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorDeleteRequest,
    VectorGetRequest,
    VectorMetadataUpdateRequest,
    VectorPayload,
    VectorRecord,
    VectorSearchRequest,
)


async def test_pgvector_live_neon_roundtrip_and_isolation() -> None:
    """
    Input:
        None.

    Processing:
        1. Skip cleanly when `TEST_POSTGRES_DSN` is not configured.
        2. Enable `pgvector` extension on live Neon PostgreSQL test branch.
        3. Create a temporary collection, upsert tenant-isolated points for two learners,
           run cosine similarity search with mandatory tenant filters, verify metadata
           update, retrieve vectors, delete vectors, and drop the test collection.

    Output:
        None: Asserts live Neon PostgreSQL pgvector roundtrip and strict tenant isolation.

    Edge Cases Considered:
        - Drops temporary test collection in `finally` so Neon stays clean.
    """
    get_settings.cache_clear()
    settings = get_settings()
    if settings.test_database_url is None:
        pytest.skip("TEST_POSTGRES_DSN not configured for live pgvector test.")

    store = PgVectorStore(dsn=settings.test_database_url.get_secret_value())
    await store.initialize()

    col = f"hv_pgv_test_{uuid.uuid4().hex[:8]}"
    l_a, g_a = uuid.uuid4(), uuid.uuid4()
    l_b, g_b = uuid.uuid4(), uuid.uuid4()
    pt_a = stable_point_uuid("ku_live_a", "v1")
    pt_b = stable_point_uuid("ku_live_b", "v1")
    try:
        health = await store.health_check()
        assert health.is_healthy is True

        await store.create_collection(
            CollectionSpec(
                collection_name=col,
                embedding_model="live_test",
                embedding_model_version="v1",
                vector_dimension=4,
                distance_metric="cosine",
            )
        )
        upserted = await store.upsert_vectors(
            col,
            [
                VectorRecord(
                    point_id=pt_a,
                    vector=[1.0, 0.0, 0.0, 0.0],
                    payload=VectorPayload(
                        knowledge_unit_id="ku_live_a",
                        learner_id=l_a,
                        goal_id=g_a,
                        resource_id=uuid.uuid4(),
                        resource_version_id=uuid.uuid4(),
                        knowledge_type="PROCEDURAL_STEP",
                        instructional_roles=["PRACTICE"],
                        language="hi-IN",
                        embedding_version="v1",
                    ),
                ),
                VectorRecord(
                    point_id=pt_b,
                    vector=[1.0, 0.0, 0.0, 0.0],
                    payload=VectorPayload(
                        knowledge_unit_id="ku_live_b",
                        learner_id=l_b,
                        goal_id=g_b,
                        resource_id=uuid.uuid4(),
                        resource_version_id=uuid.uuid4(),
                        knowledge_type="PROCEDURAL_STEP",
                        instructional_roles=["PRACTICE"],
                        language="hi-IN",
                        embedding_version="v1",
                    ),
                ),
            ],
        )
        assert upserted == 2

        filt_a = build_mandatory_tenant_filter(l_a, g_a, language="hi-IN")
        hits = await store.search_vectors(
            VectorSearchRequest(
                collection_name=col,
                query_vector=[0.99, 0.01, 0.0, 0.0],
                filter=filt_a,
                top_k=5,
            )
        )
        assert [h.knowledge_unit_id for h in hits] == ["ku_live_a"]
        assert hits[0].score > 0.99

        fetched = await store.get_vectors(
            VectorGetRequest(
                collection_name=col,
                point_ids=[pt_a, pt_b],
                filter=filt_a,
            )
        )
        assert [r.payload.knowledge_unit_id for r in fetched] == ["ku_live_a"]

        updated = await store.update_metadata(
            VectorMetadataUpdateRequest(
                collection_name=col,
                filter=filt_a,
                knowledge_unit_ids=["ku_live_a"],
                updates={"language": "en-IN"},
            )
        )
        assert updated == 1

        deleted = await store.delete_vectors(
            VectorDeleteRequest(
                collection_name=col,
                filter=build_mandatory_tenant_filter(l_a, g_a, language="en-IN"),
                knowledge_unit_ids=["ku_live_a"],
            )
        )
        assert deleted == 1
    finally:
        await store.delete_collection(col)
        await store.close()
