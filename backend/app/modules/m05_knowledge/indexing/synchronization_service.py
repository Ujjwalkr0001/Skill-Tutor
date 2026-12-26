"""Incremental synchronization and reconciliation for Module 5 KnowledgeChangeSets."""

from __future__ import annotations

import uuid

from backend.app.modules.m05_knowledge.indexing.vector_store_factory import (
    build_mandatory_tenant_filter,
    build_vector_payload,
    stable_point_uuid,
)
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    SyncReport,
    VectorDeleteRequest,
    VectorRecord,
    VectorStoreProvider,
)
from backend.app.modules.m05_knowledge.schemas import KnowledgeChangeSet, MultimodalKnowledgeUnit


async def synchronize_knowledge_changes(
    store: VectorStoreProvider,
    collection_name: str,
    change_set: KnowledgeChangeSet,
    units_by_id: dict[str, MultimodalKnowledgeUnit],
    vectors_by_id: dict[str, list[float]],
    embedding_version: str,
) -> SyncReport:
    """
    Input:
        store (VectorStoreProvider):
            Active vector store provider receiving incremental updates.
        collection_name (str):
            Target logical collection name.
        change_set (KnowledgeChangeSet):
            Module 5 durable change event describing added, updated, and removed units.
        units_by_id (dict[str, MultimodalKnowledgeUnit]):
            Active PostgreSQL knowledge units keyed by ID.
        vectors_by_id (dict[str, list[float]]):
            Precomputed embedding vectors keyed by `knowledge_unit_id`.
        embedding_version (str):
            Embedding version tag stored on each vector payload.

    Processing:
        1. Collect added and updated units that have vectors available and build `VectorRecord`s.
        2. Upsert those records idempotently into `store`.
        3. Delete removed/invalidated unit IDs scoped strictly to `(learner_id, goal_id)`.
        4. Record any missing vectors or errors cleanly in `SyncReport`.

    Output:
        SyncReport:
            Summary of upserted, deleted, skipped counts, and errors.

    Edge Cases Considered:
        - Tolerates duplicate `KnowledgeChangeSet` replay idempotently via UUIDv5 point IDs.
        - Never deletes records outside the owning `(learner_id, goal_id)`.
    """
    errors: list[str] = []
    skipped = 0
    to_upsert: list[VectorRecord] = []

    target_ids = list(
        dict.fromkeys(change_set.added_knowledge_unit_ids + change_set.updated_knowledge_unit_ids)
    )
    for unit_id in target_ids:
        unit = units_by_id.get(unit_id)
        vec = vectors_by_id.get(unit_id)
        if unit is None or not unit.is_active:
            skipped += 1
            continue
        if vec is None:
            skipped += 1
            errors.append(f"Missing vector for knowledge_unit_id={unit_id}")
            continue
        to_upsert.append(
            VectorRecord(
                point_id=stable_point_uuid(unit_id, embedding_version),
                vector=vec,
                payload=build_vector_payload(
                    unit=unit,
                    embedding_version=embedding_version,
                    index_generation=change_set.index_version,
                ),
            )
        )

    upserted = 0
    if to_upsert:
        upserted = await store.upsert_vectors(collection_name, to_upsert)

    deleted = 0
    if change_set.removed_knowledge_unit_ids:
        filt = build_mandatory_tenant_filter(
            learner_id=change_set.learner_id,
            goal_id=change_set.goal_id,
        )
        deleted = await store.delete_vectors(
            VectorDeleteRequest(
                collection_name=collection_name,
                filter=filt,
                knowledge_unit_ids=list(change_set.removed_knowledge_unit_ids),
            )
        )

    return SyncReport(
        change_set_id=change_set.change_set_id,
        collection_name=collection_name,
        upserted_count=upserted,
        deleted_count=deleted,
        skipped_count=skipped,
        errors=errors,
    )


async def reconcile_vector_store(
    store: VectorStoreProvider,
    collection_name: str,
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    active_unit_ids: set[str],
    stale_unit_ids: set[str],
) -> int:
    """
    Input:
        store (VectorStoreProvider):
            Target vector store to reconcile against authoritative PostgreSQL IDs.
        collection_name (str):
            Logical collection name.
        learner_id (uuid.UUID):
            Owning learner identifier.
        goal_id (uuid.UUID):
            Owning goal identifier.
        active_unit_ids (set[str]):
            Set of currently active knowledge unit IDs from PostgreSQL.
        stale_unit_ids (set[str]):
            Set of unit IDs known to be stale or deleted.

    Processing:
        1. Compute `to_remove = sorted(stale_unit_ids - active_unit_ids)`.
        2. Delete those stale IDs strictly inside the `(learner_id, goal_id)` scope.

    Output:
        int:
            Number of stale vector IDs removed (or targeted for removal).

    Edge Cases Considered:
        - Returns 0 cleanly when no stale IDs exist.
    """
    to_remove = sorted(stale_unit_ids - active_unit_ids)
    if not to_remove:
        return 0
    filt = build_mandatory_tenant_filter(learner_id=learner_id, goal_id=goal_id)
    return await store.delete_vectors(
        VectorDeleteRequest(
            collection_name=collection_name,
            filter=filt,
            knowledge_unit_ids=to_remove,
        )
    )
