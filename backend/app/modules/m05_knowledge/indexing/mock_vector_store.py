"""Deterministic in-memory mock implementation of VectorStoreProvider for tests."""

from __future__ import annotations

import numpy as np

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorDeleteRequest,
    VectorFilter,
    VectorGetRequest,
    VectorHealthStatus,
    VectorMetadataUpdateRequest,
    VectorRecord,
    VectorSearchHit,
    VectorSearchRequest,
)

_IMMUTABLE_KEYS = {"learner_id", "goal_id", "knowledge_unit_id"}


def matches_vector_filter(record: VectorRecord, filt: VectorFilter) -> bool:
    """
    Input:
        record (VectorRecord):
            Stored vector record whose payload is checked.
        filt (VectorFilter):
            Mandatory tenant and optional metadata filter.

    Processing:
        1. Enforce `learner_id`, `goal_id`, and `is_active` equality.
        2. Enforce optional filters (embedding_version, resource_ids, authorized versions,
           knowledge_types, instructional_roles, language, resource_type, modalities,
           and feature types).

    Output:
        bool:
            True if the record satisfies every active filter predicate.

    Edge Cases Considered:
        - Empty optional lists act as non-matching restrictions if explicitly passed,
          except `None` which means unfiltered.
    """
    p = record.payload
    if p.learner_id != filt.learner_id or p.goal_id != filt.goal_id:
        return False
    if p.is_active != filt.is_active:
        return False
    if filt.embedding_version and p.embedding_version != filt.embedding_version:
        return False
    if filt.resource_ids is not None and p.resource_id not in filt.resource_ids:
        return False
    if (
        filt.authorized_version_ids is not None
        and p.resource_version_id not in filt.authorized_version_ids
    ):
        return False
    if filt.knowledge_types is not None and p.knowledge_type not in filt.knowledge_types:
        return False
    if filt.instructional_roles is not None and not set(p.instructional_roles).intersection(
        filt.instructional_roles
    ):
        return False
    if filt.language and p.language != filt.language:
        return False
    if filt.resource_type and p.resource_type != filt.resource_type:
        return False
    if filt.available_modalities is not None and not set(p.available_modalities).intersection(
        filt.available_modalities
    ):
        return False
    return not (
        filt.available_feature_types is not None
        and not set(p.available_feature_types).intersection(filt.available_feature_types)
    )


def compute_similarity(vec_a: list[float], vec_b: list[float], metric: str) -> float:
    """
    Input:
        vec_a (list[float]):
            First numeric embedding vector.
        vec_b (list[float]):
            Second numeric embedding vector.
        metric (str):
            Distance metric (`cosine`, `dot`, or `euclid`).

    Processing:
        1. Convert inputs to float32 numpy arrays.
        2. Compute cosine similarity, dot product, or negated Euclidean distance.

    Output:
        float:
            Similarity score where higher values indicate closer matches.

    Edge Cases Considered:
        - Returns 0.0 for zero-norm vectors under cosine metric.
    """
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    if metric == "dot":
        return float(np.dot(a, b))
    if metric == "euclid":
        return float(-np.linalg.norm(a - b))
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0.0:
        return 0.0
    return float(np.dot(a, b) / denom)


class MockVectorStore:
    """In-memory tenant-isolated vector store suitable for unit and offline tests."""

    provider_name = "mock"

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize empty collection spec and record dictionaries.

        Output:
            None: Initializes MockVectorStore.

        Edge Cases Considered:
            - Requires zero external services or disk state.
        """
        self._specs: dict[str, CollectionSpec] = {}
        self._records: dict[str, dict[str, VectorRecord]] = {}

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. No-op initialization for in-memory store.

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke repeatedly.
        """

    async def health_check(self) -> VectorHealthStatus:
        """
        Input:
            None.

        Processing:
            1. Count collections and stored records.

        Output:
            VectorHealthStatus:
                Healthy status with current in-memory counts.

        Edge Cases Considered:
            - Returns zero counts when empty.
        """
        total = sum(len(bucket) for bucket in self._records.values())
        return VectorHealthStatus(
            provider=self.provider_name,
            is_healthy=True,
            detail="In-memory mock vector store ready.",
            collection_count=len(self._specs),
            vector_count=total,
        )

    async def create_collection(self, specification: CollectionSpec) -> None:
        """
        Input:
            specification (CollectionSpec):
                Collection configuration including vector dimension.

        Processing:
            1. If collection exists, verify dimension matches.
            2. Otherwise register specification and empty record bucket.

        Output:
            None.

        Edge Cases Considered:
            - Raises ValidationError if an existing collection has a different dimension.
        """
        existing = self._specs.get(specification.collection_name)
        if existing is not None:
            if existing.vector_dimension != specification.vector_dimension:
                raise ValidationError(
                    message="Vector dimension mismatch for existing collection.",
                    details={
                        "collection": specification.collection_name,
                        "expected_dim": str(existing.vector_dimension),
                        "actual_dim": str(specification.vector_dimension),
                    },
                )
            return
        self._specs[specification.collection_name] = specification
        self._records[specification.collection_name] = {}

    async def upsert_vectors(self, collection_name: str, records: list[VectorRecord]) -> int:
        """
        Input:
            collection_name (str):
                Target collection name.
            records (list[VectorRecord]):
                Records to insert or overwrite by `point_id`.

        Processing:
            1. Verify collection exists.
            2. Validate each record's vector dimension.
            3. Store deep copies keyed by `point_id`.

        Output:
            int:
                Number of records upserted.

        Edge Cases Considered:
            - Raises ValidationError on missing collection or dimension mismatch.
        """
        spec = self._specs.get(collection_name)
        if spec is None:
            raise ValidationError(
                message="Vector collection does not exist.",
                details={"collection": collection_name},
            )
        bucket = self._records[collection_name]
        for rec in records:
            if len(rec.vector) != spec.vector_dimension:
                raise ValidationError(
                    message="Record vector dimension does not match collection.",
                    details={
                        "expected_dim": str(spec.vector_dimension),
                        "actual_dim": str(len(rec.vector)),
                    },
                )
            bucket[rec.point_id] = rec.model_copy(deep=True)
        return len(records)

    async def search_vectors(self, request: VectorSearchRequest) -> list[VectorSearchHit]:
        """
        Input:
            request (VectorSearchRequest):
                Query vector, mandatory tenant filter, and top-k.

        Processing:
            1. Verify collection exists and query vector dimension matches.
            2. Filter stored records strictly via `matches_vector_filter()`.
            3. Score matching records and return top-k sorted descending.

        Output:
            list[VectorSearchHit]:
                Ranked tenant-isolated similarity hits.

        Edge Cases Considered:
            - Applies `score_threshold` when specified.
        """
        spec = self._specs.get(request.collection_name)
        if spec is None:
            return []
        if len(request.query_vector) != spec.vector_dimension:
            raise ValidationError(
                message="Query vector dimension does not match collection.",
                details={
                    "expected_dim": str(spec.vector_dimension),
                    "actual_dim": str(len(request.query_vector)),
                },
            )
        scored: list[VectorSearchHit] = []
        for rec in self._records[request.collection_name].values():
            if not matches_vector_filter(rec, request.filter):
                continue
            score = round(
                compute_similarity(request.query_vector, rec.vector, spec.distance_metric), 4
            )
            if request.score_threshold is not None and score < request.score_threshold:
                continue
            scored.append(
                VectorSearchHit(
                    point_id=rec.point_id,
                    knowledge_unit_id=rec.payload.knowledge_unit_id,
                    score=score,
                    payload=rec.payload.model_copy(deep=True),
                )
            )
        scored.sort(key=lambda hit: hit.score, reverse=True)
        return scored[: request.top_k]

    async def get_vectors(self, request: VectorGetRequest) -> list[VectorRecord]:
        """
        Input:
            request (VectorGetRequest):
                Target collection, point IDs, and tenant filter.

        Processing:
            1. Look up each requested point ID and include only tenant-matching records.

        Output:
            list[VectorRecord]:
                Authorized vector records found.

        Edge Cases Considered:
            - Excludes missing and cross-tenant points.
        """
        bucket = self._records.get(request.collection_name, {})
        found: list[VectorRecord] = []
        for pid in request.point_ids:
            rec = bucket.get(pid)
            if rec is not None and matches_vector_filter(rec, request.filter):
                found.append(rec.model_copy(deep=True))
        return found

    async def delete_vectors(self, request: VectorDeleteRequest) -> int:
        """
        Input:
            request (VectorDeleteRequest):
                Collection, tenant filter, and point or knowledge unit IDs to delete.

        Processing:
            1. Identify records matching both the tenant filter and requested IDs.
            2. Remove them from the collection bucket.

        Output:
            int:
                Number of records deleted.

        Edge Cases Considered:
            - Never removes records owned by another learner or goal.
        """
        bucket = self._records.get(request.collection_name, {})
        pid_set = set(request.point_ids)
        ku_set = set(request.knowledge_unit_ids)
        to_delete: list[str] = []
        for pid, rec in bucket.items():
            if not matches_vector_filter(rec, request.filter):
                continue
            if (
                (not pid_set and not ku_set)
                or pid in pid_set
                or rec.payload.knowledge_unit_id in ku_set
            ):
                to_delete.append(pid)
        for pid in to_delete:
            del bucket[pid]
        return len(to_delete)

    async def update_metadata(self, request: VectorMetadataUpdateRequest) -> int:
        """
        Input:
            request (VectorMetadataUpdateRequest):
                Collection, tenant filter, target IDs, and metadata field updates.

        Processing:
            1. Reject updates attempting to mutate immutable tenant ownership keys.
            2. Patch payload fields on matching records.

        Output:
            int:
                Number of updated records.

        Edge Cases Considered:
            - Raises ValidationError if immutable keys are included in `updates`.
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
        return updated

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. No-op cleanup for in-memory store.

        Output:
            None.

        Edge Cases Considered:
            - Preserves state if not explicitly cleared.
        """
