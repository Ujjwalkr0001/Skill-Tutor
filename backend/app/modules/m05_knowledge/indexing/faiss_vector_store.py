"""Local FAISS CPU implementation of VectorStoreProvider preserving offline parity."""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m05_knowledge.indexing.mock_vector_store import matches_vector_filter
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorDeleteRequest,
    VectorGetRequest,
    VectorHealthStatus,
    VectorMetadataUpdateRequest,
    VectorRecord,
    VectorSearchHit,
    VectorSearchRequest,
)

_IMMUTABLE_KEYS = {"learner_id", "goal_id", "knowledge_unit_id"}


class FAISSVectorStore:
    """FAISS CPU IndexFlatIP/IndexFlatL2 vector store with JSON payload persistence."""

    provider_name = "faiss"

    def __init__(self, root_dir: Path | str) -> None:
        """
        Input:
            root_dir (Path | str):
                Root directory where local FAISS collections are persisted.

        Processing:
            1. Store resolved directory path under `<root_dir>/vector_collections`.
            2. Initialize in-memory caches for specs and records.

        Output:
            None: Initializes FAISSVectorStore.

        Edge Cases Considered:
            - Creates directories lazily on `initialize()` or `create_collection()`.
        """
        self._base_dir = Path(root_dir).resolve() / "vector_collections"
        self._specs: dict[str, CollectionSpec] = {}
        self._records: dict[str, dict[str, VectorRecord]] = {}

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Ensure the base storage directory exists.
            2. Load any previously persisted collection specs and records from disk.

        Output:
            None.

        Edge Cases Considered:
            - Silently skips empty directory when starting fresh.
        """
        self._base_dir.mkdir(parents=True, exist_ok=True)
        for col_dir in self._base_dir.iterdir():
            if not col_dir.is_dir():
                continue
            spec_path = col_dir / "spec.json"
            records_path = col_dir / "records.json"
            if spec_path.is_file():
                spec = CollectionSpec.model_validate_json(spec_path.read_text(encoding="utf-8"))
                self._specs[spec.collection_name] = spec
                self._records[spec.collection_name] = {}
                if records_path.is_file():
                    raw_list = json.loads(records_path.read_text(encoding="utf-8"))
                    for item in raw_list:
                        rec = VectorRecord.model_validate(item)
                        self._records[spec.collection_name][rec.point_id] = rec

    def _persist_collection(self, collection_name: str) -> None:
        """
        Input:
            collection_name (str):
                Collection identifier to flush atomically to disk.

        Processing:
            1. Build a FAISS index (`IndexFlatIP` for cosine/dot, `IndexFlatL2` for euclid).
            2. Write spec, records JSON, and `.faiss` binary to `.tmp` files and atomically
               replace final paths using `os.replace()`.

        Output:
            None: Persists collection state to disk.

        Edge Cases Considered:
            - Handles empty record sets safely by persisting a zero-count FAISS index.
        """
        import faiss

        spec = self._specs[collection_name]
        records = list(self._records[collection_name].values())
        col_dir = self._base_dir / collection_name
        col_dir.mkdir(parents=True, exist_ok=True)

        index = (
            faiss.IndexFlatL2(spec.vector_dimension)
            if spec.distance_metric == "euclid"
            else faiss.IndexFlatIP(spec.vector_dimension)
        )
        if records:
            matrix = np.ascontiguousarray([r.vector for r in records], dtype=np.float32)
            if spec.distance_metric == "cosine":
                norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                norms[norms == 0.0] = 1.0
                matrix = matrix / norms
            index.add(matrix)

        tmp_idx = col_dir / "index.faiss.tmp"
        final_idx = col_dir / "index.faiss"
        faiss.write_index(index, str(tmp_idx))
        os.replace(tmp_idx, final_idx)

        tmp_spec = col_dir / "spec.json.tmp"
        tmp_spec.write_text(spec.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp_spec, col_dir / "spec.json")

        tmp_recs = col_dir / "records.json.tmp"
        tmp_recs.write_text(
            json.dumps([r.model_dump(mode="json") for r in records]),
            encoding="utf-8",
        )
        os.replace(tmp_recs, col_dir / "records.json")

    async def health_check(self) -> VectorHealthStatus:
        """
        Input:
            None.

        Processing:
            1. Return health status with local collection and vector counts.

        Output:
            VectorHealthStatus:
                Healthy status describing the local FAISS store.

        Edge Cases Considered:
            - Works completely offline with no external dependencies.
        """
        total = sum(len(b) for b in self._records.values())
        return VectorHealthStatus(
            provider=self.provider_name,
            is_healthy=True,
            detail=f"Local FAISS store ready at {self._base_dir.name}.",
            collection_count=len(self._specs),
            vector_count=total,
        )

    async def create_collection(self, specification: CollectionSpec) -> None:
        """
        Input:
            specification (CollectionSpec):
                Collection metadata and embedding dimension.

        Processing:
            1. Verify dimension compatibility if collection already exists.
            2. Register and atomically persist the new collection.

        Output:
            None.

        Edge Cases Considered:
            - Raises ValidationError if existing dimension conflicts.
        """
        existing = self._specs.get(specification.collection_name)
        if existing is not None:
            if existing.vector_dimension != specification.vector_dimension:
                raise ValidationError(
                    message="FAISS collection dimension mismatch.",
                    details={
                        "collection": specification.collection_name,
                        "expected_dim": str(existing.vector_dimension),
                        "actual_dim": str(specification.vector_dimension),
                    },
                )
            return
        self._specs[specification.collection_name] = specification
        self._records[specification.collection_name] = {}
        self._persist_collection(specification.collection_name)

    async def upsert_vectors(self, collection_name: str, records: list[VectorRecord]) -> int:
        """
        Input:
            collection_name (str):
                Target collection identifier.
            records (list[VectorRecord]):
                Vector records to insert or replace.

        Processing:
            1. Validate collection existence and vector dimensions.
            2. Update in-memory records and flush FAISS index atomically.

        Output:
            int:
                Number of records upserted.

        Edge Cases Considered:
            - Returns 0 without disk writes when `records` is empty.
        """
        if not records:
            return 0
        spec = self._specs.get(collection_name)
        if spec is None:
            raise ValidationError(
                message="FAISS collection does not exist.",
                details={"collection": collection_name},
            )
        bucket = self._records[collection_name]
        for rec in records:
            if len(rec.vector) != spec.vector_dimension:
                raise ValidationError(
                    message="Vector dimension does not match FAISS collection.",
                    details={"expected_dim": str(spec.vector_dimension)},
                )
            bucket[rec.point_id] = rec.model_copy(deep=True)
        self._persist_collection(collection_name)
        return len(records)

    async def search_vectors(self, request: VectorSearchRequest) -> list[VectorSearchHit]:
        """
        Input:
            request (VectorSearchRequest):
                Query vector, mandatory tenant filter, and top-k limit.

        Processing:
            1. Filter records to authorized tenant scope before building candidate matrix.
            2. Execute exact FAISS search over tenant-authorized candidates.
            3. Convert distances/inner-products to ranked `VectorSearchHit` items.

        Output:
            list[VectorSearchHit]:
                Ranked tenant-isolated hits.

        Edge Cases Considered:
            - Returns `[]` when collection is missing or zero records match tenant filter.
        """
        spec = self._specs.get(request.collection_name)
        if spec is None:
            return []
        candidates = [
            rec
            for rec in self._records[request.collection_name].values()
            if matches_vector_filter(rec, request.filter)
        ]
        if not candidates:
            return []

        dim = spec.vector_dimension
        if len(request.query_vector) != dim:
            raise ValidationError(
                message="Query vector dimension mismatch.",
                details={"expected_dim": str(dim)},
            )

        import faiss

        matrix = np.ascontiguousarray([c.vector for c in candidates], dtype=np.float32)
        q_mat = np.ascontiguousarray([request.query_vector], dtype=np.float32)
        if spec.distance_metric == "euclid":
            idx = faiss.IndexFlatL2(dim)
        else:
            idx = faiss.IndexFlatIP(dim)
            if spec.distance_metric == "cosine":
                m_norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                m_norms[m_norms == 0.0] = 1.0
                matrix = matrix / m_norms
                q_norm = np.linalg.norm(q_mat, axis=1, keepdims=True)
                q_norm[q_norm == 0.0] = 1.0
                q_mat = q_mat / q_norm
        idx.add(matrix)

        k = min(max(1, request.top_k), len(candidates))
        scores, indices = idx.search(q_mat, k)
        hits: list[VectorSearchHit] = []
        for raw_score, row_idx in zip(scores[0].tolist(), indices[0].tolist(), strict=False):
            if not (0 <= row_idx < len(candidates)):
                continue
            score = round(float(-raw_score if spec.distance_metric == "euclid" else raw_score), 4)
            if request.score_threshold is not None and score < request.score_threshold:
                continue
            rec = candidates[row_idx]
            hits.append(
                VectorSearchHit(
                    point_id=rec.point_id,
                    knowledge_unit_id=rec.payload.knowledge_unit_id,
                    score=score,
                    payload=rec.payload.model_copy(deep=True),
                )
            )
        return hits

    async def get_vectors(self, request: VectorGetRequest) -> list[VectorRecord]:
        """
        Input:
            request (VectorGetRequest):
                Collection, point IDs, and mandatory tenant filter.

        Processing:
            1. Retrieve matching records strictly inside tenant filter.

        Output:
            list[VectorRecord]:
                Authorized stored records.

        Edge Cases Considered:
            - Omits missing or cross-tenant records.
        """
        bucket = self._records.get(request.collection_name, {})
        return [
            bucket[pid].model_copy(deep=True)
            for pid in request.point_ids
            if pid in bucket and matches_vector_filter(bucket[pid], request.filter)
        ]

    async def delete_vectors(self, request: VectorDeleteRequest) -> int:
        """
        Input:
            request (VectorDeleteRequest):
                Collection, tenant filter, and target IDs.

        Processing:
            1. Remove matching tenant-authorized records and re-persist FAISS index.

        Output:
            int:
                Number of records deleted.

        Edge Cases Considered:
            - Leaves index untouched if zero records match.
        """
        bucket = self._records.get(request.collection_name, {})
        pid_set = set(request.point_ids)
        ku_set = set(request.knowledge_unit_ids)
        to_delete = [
            pid
            for pid, rec in bucket.items()
            if matches_vector_filter(rec, request.filter)
            and (
                (not pid_set and not ku_set)
                or pid in pid_set
                or rec.payload.knowledge_unit_id in ku_set
            )
        ]
        if not to_delete:
            return 0
        for pid in to_delete:
            del bucket[pid]
        self._persist_collection(request.collection_name)
        return len(to_delete)

    async def update_metadata(self, request: VectorMetadataUpdateRequest) -> int:
        """
        Input:
            request (VectorMetadataUpdateRequest):
                Collection, tenant filter, target IDs, and field patches.

        Processing:
            1. Block mutation of immutable ownership keys.
            2. Apply patches to matching records and persist updated JSON.

        Output:
            int:
                Number of records updated.

        Edge Cases Considered:
            - Raises ValidationError if caller tries to alter tenant keys.
        """
        forbidden = _IMMUTABLE_KEYS.intersection(request.updates.keys())
        if forbidden:
            raise ValidationError(
                message="Cannot mutate immutable tenant ownership metadata keys.",
                details={"keys": ",".join(sorted(forbidden))},
            )
        bucket = self._records.get(request.collection_name, {})
        pid_set = set(request.point_ids)
        ku_set = set(request.knowledge_unit_ids)
        updated = 0
        for pid, rec in bucket.items():
            if not matches_vector_filter(rec, request.filter):
                continue
            if (
                (pid_set or ku_set)
                and pid not in pid_set
                and rec.payload.knowledge_unit_id not in ku_set
            ):
                continue
            data = rec.payload.model_dump()
            data.update(request.updates)
            rec.payload = rec.payload.model_validate(data)
            updated += 1
        if updated > 0:
            self._persist_collection(request.collection_name)
        return updated

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. No-op cleanup for local file-backed FAISS store.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke repeatedly.
        """
