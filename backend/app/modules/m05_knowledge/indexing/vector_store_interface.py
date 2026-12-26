"""Typed provider-agnostic contracts and protocol for configurable vector stores."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

DistanceMetric = Literal["cosine", "dot", "euclid"]


def _utc_now() -> datetime:
    """
    Input:
        None.

    Processing:
        1. Return the current timezone-aware UTC datetime.

    Output:
        datetime:
            Current UTC timestamp.

    Edge Cases Considered:
        - Avoids naive datetime objects.
    """
    return datetime.now(UTC)


class CollectionSpec(BaseModel):
    """Specification describing a logical vector collection and embedding space."""

    collection_name: str = Field(..., min_length=1, max_length=128)
    embedding_model: str = Field(..., min_length=1, max_length=128)
    embedding_model_version: str = Field(..., min_length=1, max_length=64)
    vector_dimension: int = Field(..., ge=1, le=8192)
    distance_metric: DistanceMetric = "cosine"
    normalization_strategy: str = "l2"
    collection_generation: int = Field(default=1, ge=1)
    created_at: datetime = Field(default_factory=_utc_now)


class VectorPayload(BaseModel):
    """Minimal tenant-scoped payload stored alongside each vector record."""

    knowledge_unit_id: str
    learner_id: uuid.UUID
    goal_id: uuid.UUID
    resource_id: uuid.UUID
    resource_version_id: uuid.UUID
    knowledge_type: str
    instructional_roles: list[str] = Field(default_factory=list)
    language: str | None = None
    resource_type: str | None = None
    available_modalities: list[str] = Field(default_factory=list)
    available_feature_types: list[str] = Field(default_factory=list)
    embedding_version: str
    index_generation: int = Field(default=1, ge=1)
    is_active: bool = True


class VectorRecord(BaseModel):
    """Single vector point record with stable point UUID and structured payload."""

    point_id: str
    vector: list[float]
    payload: VectorPayload


class VectorFilter(BaseModel):
    """Trusted tenant-isolated filter constructed exclusively by backend code."""

    learner_id: uuid.UUID
    goal_id: uuid.UUID
    is_active: bool = True
    embedding_version: str | None = None
    resource_ids: list[uuid.UUID] | None = None
    authorized_version_ids: list[uuid.UUID] | None = None
    knowledge_types: list[str] | None = None
    instructional_roles: list[str] | None = None
    language: str | None = None
    resource_type: str | None = None
    available_modalities: list[str] | None = None
    available_feature_types: list[str] | None = None


class VectorSearchRequest(BaseModel):
    """Typed similarity search request enforcing mandatory tenant filtering."""

    collection_name: str
    query_vector: list[float]
    filter: VectorFilter
    top_k: int = Field(default=5, ge=1, le=100)
    score_threshold: float | None = None


class VectorSearchHit(BaseModel):
    """Provider-independent search hit returned to downstream modules."""

    point_id: str
    knowledge_unit_id: str
    score: float
    payload: VectorPayload


class VectorGetRequest(BaseModel):
    """Request to fetch stored vectors by point IDs within a tenant scope."""

    collection_name: str
    point_ids: list[str]
    filter: VectorFilter


class VectorDeleteRequest(BaseModel):
    """Request to delete vectors by point IDs or knowledge unit IDs within a tenant."""

    collection_name: str
    filter: VectorFilter
    point_ids: list[str] = Field(default_factory=list)
    knowledge_unit_ids: list[str] = Field(default_factory=list)


class VectorMetadataUpdateRequest(BaseModel):
    """Request to patch metadata fields (such as `is_active`) on existing vectors."""

    collection_name: str
    filter: VectorFilter
    point_ids: list[str] = Field(default_factory=list)
    knowledge_unit_ids: list[str] = Field(default_factory=list)
    updates: dict[str, bool | int | str | list[str]] = Field(default_factory=dict)


class VectorHealthStatus(BaseModel):
    """Health check response reported by a vector store provider."""

    provider: str
    is_healthy: bool
    detail: str = ""
    collection_count: int = 0
    vector_count: int = 0


class MigrationReport(BaseModel):
    """Summary of a FAISS-to-Qdrant (or provider-to-provider) batch migration."""

    source_provider: str
    target_provider: str
    collection_name: str
    dry_run: bool
    total_records: int
    migrated_records: int
    skipped_records: int
    failed_batches: int
    validated: bool
    missing_unit_ids: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class RetrievalComparisonReport(BaseModel):
    """Comparison of top-k hits between source and target vector store providers."""

    query_count: int
    average_overlap_at_k: float
    source_provider: str
    target_provider: str
    mismatched_queries: int


class SyncReport(BaseModel):
    """Outcome of synchronizing a Module 5 KnowledgeChangeSet to the vector store."""

    change_set_id: str
    collection_name: str
    upserted_count: int
    deleted_count: int
    skipped_count: int
    errors: list[str] = Field(default_factory=list)


@runtime_checkable
class VectorStoreProvider(Protocol):
    """Provider-agnostic async interface implemented by Mock, FAISS, and Qdrant stores."""

    provider_name: str

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize provider connections, directories, or in-memory structures.

        Output:
            None: Prepares the vector store for requests.

        Edge Cases Considered:
            - Should be idempotent if called multiple times.
        """
        ...

    async def health_check(self) -> VectorHealthStatus:
        """
        Input:
            None.

        Processing:
            1. Check provider reachability and collect lightweight stats.

        Output:
            VectorHealthStatus:
                Provider health flag, detail message, and counts.

        Edge Cases Considered:
            - Reports `is_healthy=False` cleanly without crashing caller.
        """
        ...

    async def create_collection(self, specification: CollectionSpec) -> None:
        """
        Input:
            specification (CollectionSpec):
                Target collection metadata including dimension and distance metric.

        Processing:
            1. Create collection if missing or validate compatibility if existing.

        Output:
            None: Ensures collection exists with matching dimension.

        Edge Cases Considered:
            - Raises error when existing collection dimension conflicts with spec.
        """
        ...

    async def upsert_vectors(self, collection_name: str, records: list[VectorRecord]) -> int:
        """
        Input:
            collection_name (str):
                Target logical collection identifier.
            records (list[VectorRecord]):
                Vector records with stable UUIDs and tenant payloads.

        Processing:
            1. Insert or update each record atomically in batches.

        Output:
            int:
                Number of records upserted.

        Edge Cases Considered:
            - Empty list returns 0 without network overhead.
        """
        ...

    async def search_vectors(self, request: VectorSearchRequest) -> list[VectorSearchHit]:
        """
        Input:
            request (VectorSearchRequest):
                Query vector, mandatory tenant filter, and top-k limit.

        Processing:
            1. Execute similarity search restricted by mandatory tenant filters.

        Output:
            list[VectorSearchHit]:
                Ranked search hits within the authorized tenant scope.

        Edge Cases Considered:
            - Never returns records belonging to another learner or goal.
        """
        ...

    async def get_vectors(self, request: VectorGetRequest) -> list[VectorRecord]:
        """
        Input:
            request (VectorGetRequest):
                Collection, point IDs, and mandatory tenant filter.

        Processing:
            1. Fetch matching records constrained to the authenticated tenant.

        Output:
            list[VectorRecord]:
                Retrieved vector records.

        Edge Cases Considered:
            - Missing or cross-tenant point IDs are excluded silently.
        """
        ...

    async def delete_vectors(self, request: VectorDeleteRequest) -> int:
        """
        Input:
            request (VectorDeleteRequest):
                Collection, tenant filter, and target point or knowledge unit IDs.

        Processing:
            1. Delete matching records scoped strictly to the tenant filter.

        Output:
            int:
                Count of deleted records.

        Edge Cases Considered:
            - Never deletes records outside the tenant filter.
        """
        ...

    async def update_metadata(self, request: VectorMetadataUpdateRequest) -> int:
        """
        Input:
            request (VectorMetadataUpdateRequest):
                Collection, tenant filter, target IDs, and payload field patches.

        Processing:
            1. Apply allowed payload updates to matching records inside the tenant.

        Output:
            int:
                Count of updated records.

        Edge Cases Considered:
            - Cannot overwrite immutable tenant ownership keys (`learner_id`, `goal_id`).
        """
        ...

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Release underlying HTTP/gRPC connections or open handles.

        Output:
            None: Cleans up resources.

        Edge Cases Considered:
            - Safe to call repeatedly.
        """
        ...
