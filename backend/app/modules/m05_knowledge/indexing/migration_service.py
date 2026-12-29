"""Resumable, idempotent, rollback-safe FAISS-to-Qdrant vector migration service."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m05_knowledge.indexing.vector_store_factory import (
    build_mandatory_tenant_filter,
    build_vector_payload,
    stable_point_uuid,
)
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    MigrationReport,
    RetrievalComparisonReport,
    VectorGetRequest,
    VectorRecord,
    VectorSearchRequest,
    VectorStoreProvider,
)
from backend.app.modules.m05_knowledge.schemas import IndexManifest, MultimodalKnowledgeUnit


def load_existing_faiss_embeddings(
    root_dir: Path,
    manifest: IndexManifest,
    units_by_id: dict[str, MultimodalKnowledgeUnit],
) -> list[VectorRecord]:
    """
    Input:
        root_dir (Path):
            Storage root directory containing published FAISS indexes.
        manifest (IndexManifest):
            Module 5 published FAISS index manifest.
        units_by_id (dict[str, MultimodalKnowledgeUnit]):
            Map from `knowledge_unit_id` to active PostgreSQL knowledge unit.

    Processing:
        1. Locate `.faiss` and `_ids.json` files referenced by `manifest.storage_key`.
        2. Reconstruct stored float vectors without regenerating embeddings.
        3. Pair each vector with its compact `VectorPayload` and stable UUIDv5.

    Output:
        list[VectorRecord]:
            Migration-ready vector records preserving original embeddings and provenance.

    Edge Cases Considered:
        - Skips orphaned IDs not present in `units_by_id`.
        - Raises ValidationError if index files are missing.
    """
    index_path = (root_dir.resolve() / manifest.storage_key).resolve()
    ids_path = index_path.with_name(index_path.stem + "_ids.json")
    if not index_path.is_file() or not ids_path.is_file():
        raise ValidationError(
            message="FAISS index files required for migration are missing.",
            details={"storage_key": manifest.storage_key},
        )

    import faiss

    index = faiss.read_index(str(index_path))
    unit_ids: list[str] = json.loads(ids_path.read_text(encoding="utf-8"))
    emb_version = f"{manifest.embedding_model}_{manifest.embedding_model_version}"

    records: list[VectorRecord] = []
    for row_idx, unit_id in enumerate(unit_ids):
        unit = units_by_id.get(unit_id)
        if unit is None:
            continue
        vec = [float(x) for x in index.reconstruct(row_idx)]
        records.append(
            VectorRecord(
                point_id=stable_point_uuid(unit_id, emb_version),
                vector=vec,
                payload=build_vector_payload(
                    unit=unit,
                    embedding_version=emb_version,
                    index_generation=manifest.generation,
                ),
            )
        )
    return records


def prepare_migration_batch(
    records: list[VectorRecord],
    batch_size: int = 64,
) -> list[list[VectorRecord]]:
    """
    Input:
        records (list[VectorRecord]):
            Full list of migration-ready records.
        batch_size (int):
            Maximum number of records per upsert batch.

    Processing:
        1. Slice `records` into contiguous non-empty batches of size `batch_size`.

    Output:
        list[list[VectorRecord]]:
            Ordered list of record batches.

    Edge Cases Considered:
        - Rejects non-positive `batch_size` with ValidationError.
        - Returns `[]` for empty record input.
    """
    if batch_size <= 0:
        raise ValidationError(message="Migration batch_size must be positive.")
    return [records[i : i + batch_size] for i in range(0, len(records), batch_size)]


async def migrate_vector_batch(
    target_store: VectorStoreProvider,
    collection_name: str,
    batch: list[VectorRecord],
) -> int:
    """
    Input:
        target_store (VectorStoreProvider):
            Destination vector store provider.
        collection_name (str):
            Destination logical collection name.
        batch (list[VectorRecord]):
            Batch of records to upsert.

    Processing:
        1. Delegate idempotent batch upsert to `target_store.upsert_vectors()`.

    Output:
        int:
            Number of records upserted in this batch.

    Edge Cases Considered:
        - Empty batch returns 0 without network calls.
    """
    if not batch:
        return 0
    return await target_store.upsert_vectors(collection_name, batch)


async def validate_migrated_vectors(
    target_store: VectorStoreProvider,
    collection_name: str,
    expected_records: list[VectorRecord],
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
) -> list[str]:
    """
    Input:
        target_store (VectorStoreProvider):
            Destination vector store provider to verify.
        collection_name (str):
            Target collection containing migrated records.
        expected_records (list[VectorRecord]):
            Records expected to exist in the target store.
        learner_id (uuid.UUID):
            Tenant learner ID.
        goal_id (uuid.UUID):
            Tenant goal ID.

    Processing:
        1. Fetch migrated points by stable UUID inside mandatory tenant filter.
        2. Compare returned `knowledge_unit_id` set against expected IDs.

    Output:
        list[str]:
            Missing `knowledge_unit_id` strings (empty list means fully validated).

    Edge Cases Considered:
        - Returns `[]` immediately when `expected_records` is empty.
    """
    if not expected_records:
        return []
    filt = build_mandatory_tenant_filter(learner_id=learner_id, goal_id=goal_id)
    found = await target_store.get_vectors(
        VectorGetRequest(
            collection_name=collection_name,
            point_ids=[r.point_id for r in expected_records],
            filter=filt,
        )
    )
    found_ids = {r.payload.knowledge_unit_id for r in found}
    return [
        r.payload.knowledge_unit_id
        for r in expected_records
        if r.payload.knowledge_unit_id not in found_ids
    ]


async def compare_provider_retrieval(
    source_store: VectorStoreProvider,
    target_store: VectorStoreProvider,
    collection_name: str,
    query_vectors: list[list[float]],
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    top_k: int = 5,
) -> RetrievalComparisonReport:
    """
    Input:
        source_store (VectorStoreProvider):
            Original vector store (e.g., FAISS).
        target_store (VectorStoreProvider):
            Destination vector store (e.g., Qdrant or Mock).
        collection_name (str):
            Logical collection queried on both providers.
        query_vectors (list[list[float]]):
            Evaluation query vectors.
        learner_id (uuid.UUID):
            Tenant learner ID.
        goal_id (uuid.UUID):
            Tenant goal ID.
        top_k (int):
            Number of hits compared per query.

    Processing:
        1. Run each query against both providers under the same mandatory tenant filter.
        2. Compute top-k ID overlap ratio for each query.

    Output:
        RetrievalComparisonReport:
            Average overlap@k and mismatch count across evaluated queries.

    Edge Cases Considered:
        - Empty query list returns average overlap of 1.0 with 0 mismatches.
    """
    if not query_vectors:
        return RetrievalComparisonReport(
            query_count=0,
            average_overlap_at_k=1.0,
            source_provider=source_store.provider_name,
            target_provider=target_store.provider_name,
            mismatched_queries=0,
        )
    filt = build_mandatory_tenant_filter(learner_id=learner_id, goal_id=goal_id)
    overlaps: list[float] = []
    mismatches = 0
    for q_vec in query_vectors:
        req = VectorSearchRequest(
            collection_name=collection_name,
            query_vector=q_vec,
            filter=filt,
            top_k=top_k,
        )
        src_ids = {h.knowledge_unit_id for h in await source_store.search_vectors(req)}
        tgt_ids = {h.knowledge_unit_id for h in await target_store.search_vectors(req)}
        union = src_ids | tgt_ids
        overlap = (len(src_ids & tgt_ids) / len(union)) if union else 1.0
        overlaps.append(overlap)
        if overlap < 1.0:
            mismatches += 1
    return RetrievalComparisonReport(
        query_count=len(query_vectors),
        average_overlap_at_k=round(sum(overlaps) / len(overlaps), 4),
        source_provider=source_store.provider_name,
        target_provider=target_store.provider_name,
        mismatched_queries=mismatches,
    )


async def run_faiss_to_provider_migration(
    root_dir: Path,
    manifest: IndexManifest,
    units_by_id: dict[str, MultimodalKnowledgeUnit],
    target_store: VectorStoreProvider,
    collection_spec: CollectionSpec,
    batch_size: int = 64,
    dry_run: bool = False,
) -> MigrationReport:
    """
    Input:
        root_dir (Path):
            Storage root hosting existing FAISS indexes (always preserved).
        manifest (IndexManifest):
            Source FAISS index manifest.
        units_by_id (dict[str, MultimodalKnowledgeUnit]):
            Active PostgreSQL knowledge units for payload reconstruction.
        target_store (VectorStoreProvider):
            Destination provider (Qdrant or Mock).
        collection_spec (CollectionSpec):
            Target collection specification.
        batch_size (int):
            Number of vectors per batch upsert.
        dry_run (bool):
            When True, validates records without mutating the target store.

    Processing:
        1. Load existing FAISS vectors and validate dimensions match `collection_spec`.
        2. If `dry_run=True`, return plan summary without writing to target.
        3. Ensure collection exists, batch upsert records, and validate migrated IDs.
        4. Never delete existing FAISS files.

    Output:
        MigrationReport:
            Detailed migration and validation status report.

    Edge Cases Considered:
        - Records failed batches without crashing or deleting source FAISS indexes.
        - Validates dimension compatibility before uploading any points.
    """
    records = load_existing_faiss_embeddings(root_dir, manifest, units_by_id)
    notes = ["Source FAISS index files are preserved intact."]

    for rec in records:
        if len(rec.vector) != collection_spec.vector_dimension:
            raise ValidationError(
                message="FAISS embedding dimension conflicts with target collection spec.",
                details={
                    "faiss_dim": str(len(rec.vector)),
                    "target_dim": str(collection_spec.vector_dimension),
                },
            )

    if dry_run:
        notes.append("Dry-run mode: no writes performed on target vector store.")
        return MigrationReport(
            source_provider="faiss",
            target_provider=target_store.provider_name,
            collection_name=collection_spec.collection_name,
            dry_run=True,
            total_records=len(records),
            migrated_records=0,
            skipped_records=len(records),
            failed_batches=0,
            validated=True,
            notes=notes,
        )

    await target_store.create_collection(collection_spec)
    batches = prepare_migration_batch(records, batch_size=batch_size)
    migrated = 0
    failed = 0
    for batch in batches:
        try:
            migrated += await migrate_vector_batch(
                target_store, collection_spec.collection_name, batch
            )
        except Exception as exc:
            failed += 1
            notes.append(f"Batch failed: {exc}")

    missing = await validate_migrated_vectors(
        target_store,
        collection_spec.collection_name,
        records,
        manifest.learner_id,
        manifest.goal_id,
    )
    return MigrationReport(
        source_provider="faiss",
        target_provider=target_store.provider_name,
        collection_name=collection_spec.collection_name,
        dry_run=False,
        total_records=len(records),
        migrated_records=migrated,
        skipped_records=0,
        failed_batches=failed,
        validated=(failed == 0 and len(missing) == 0),
        missing_unit_ids=missing,
        notes=notes,
    )


def publish_vector_store_configuration(
    state_file_path: Path,
    active_provider: str,
    collection_name: str,
    previous_provider: str | None = None,
) -> dict[str, str]:
    """
    Input:
        state_file_path (Path):
            Local JSON state file storing the active vector store pointer for rollback.
        active_provider (str):
            Newly validated provider identifier.
        collection_name (str):
            Active logical collection name.
        previous_provider (str | None):
            Optional previous provider recorded for rollback safety.

    Processing:
        1. Write active configuration JSON to a temporary file.
        2. Atomically replace `state_file_path` via `os.replace()`.

    Output:
        dict[str, str]:
            Published configuration dictionary.

    Edge Cases Considered:
        - Preserves previous provider reference so rollback is explicit and reversible.
    """
    state_file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "active_provider": active_provider,
        "collection_name": collection_name,
        "previous_provider": previous_provider or "faiss",
    }
    tmp = state_file_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, state_file_path)
    return payload
