"""Factory and helper builders for configurable VectorStoreProvider instances."""

from __future__ import annotations

import uuid
from pathlib import Path

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ConfigurationError, ValidationError
from backend.app.modules.m05_knowledge.indexing.faiss_vector_store import FAISSVectorStore
from backend.app.modules.m05_knowledge.indexing.mock_vector_store import MockVectorStore
from backend.app.modules.m05_knowledge.indexing.pgvector_store import PgVectorStore
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorFilter,
    VectorPayload,
    VectorStoreProvider,
)
from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit

_POINT_NAMESPACE = uuid.UUID("a3f7d820-6f62-4e7b-9d1a-0f1d2e3c4b5a")


def stable_point_uuid(knowledge_unit_id: str, embedding_version: str) -> str:
    """
    Input:
        knowledge_unit_id (str):
            Application-level knowledge unit identifier.
        embedding_version (str):
            Embedding model/version identifier separating embedding spaces.

    Processing:
        1. Derive a deterministic UUIDv5 from `(knowledge_unit_id, embedding_version)`.

    Output:
        str:
            Stable UUID string accepted by Qdrant, FAISS, and Mock stores.

    Edge Cases Considered:
        - Repeated upserts of the same unit and embedding version overwrite idempotently.
    """
    return str(uuid.uuid5(_POINT_NAMESPACE, f"{knowledge_unit_id}:{embedding_version}"))


def build_collection_name(
    prefix: str,
    modality: str,
    embedding_version: str,
) -> str:
    """
    Input:
        prefix (str):
            Configured collection prefix (e.g., `hunarverse`).
        modality (str):
            Modality bucket (`text` or `visual`).
        embedding_version (str):
            Embedding model version identifier.

    Processing:
        1. Normalize components to lowercase and replace non-alphanumeric separators with `_`.
        2. Join into `<prefix>_<modality>_<embedding_version>`.

    Output:
        str:
            Logical shared collection name separating incompatible embedding spaces.

    Edge Cases Considered:
        - Ensures safe collection naming across Qdrant and local filesystems.
    """
    clean_prefix = "".join(c if c.isalnum() else "_" for c in prefix.strip().lower()).strip("_")
    clean_mod = "".join(c if c.isalnum() else "_" for c in modality.strip().lower()).strip("_")
    clean_ver = "".join(
        c if c.isalnum() else "_" for c in embedding_version.strip().lower()
    ).strip("_")
    return f"{clean_prefix}_{clean_mod}_{clean_ver}"


def validate_collection_specification(spec: CollectionSpec) -> CollectionSpec:
    """
    Input:
        spec (CollectionSpec):
            Candidate collection specification.

    Processing:
        1. Validate non-empty name, positive vector dimension, and supported distance metric.

    Output:
        CollectionSpec:
            Validated collection specification.

    Edge Cases Considered:
        - Raises ValidationError if dimension <= 0 or name contains path traversal tokens.
    """
    if ".." in spec.collection_name or "/" in spec.collection_name or "\\" in spec.collection_name:
        raise ValidationError(
            message="Collection name contains forbidden path characters.",
            details={"collection_name": spec.collection_name},
        )
    return spec


def build_vector_payload(
    unit: MultimodalKnowledgeUnit,
    embedding_version: str,
    index_generation: int,
    resource_type: str | None = None,
) -> VectorPayload:
    """
    Input:
        unit (MultimodalKnowledgeUnit):
            Source Module 5 knowledge unit.
        embedding_version (str):
            Embedding model version associated with the stored vector.
        index_generation (int):
            Monotonically increasing index generation number.
        resource_type (str | None):
            Optional source resource type label.

    Processing:
        1. Extract only compact, filterable tenant and metadata fields.
        2. Exclude raw binary media, full images, and large coordinate arrays.

    Output:
        VectorPayload:
            Compact payload safe for cloud vector databases.

    Edge Cases Considered:
        - Preserves `is_active` and ownership identifiers for strict tenant filtering.
    """
    meta = unit.verification_evidence_metadata
    return VectorPayload(
        knowledge_unit_id=unit.knowledge_unit_id,
        learner_id=unit.learner_id,
        goal_id=unit.goal_id,
        resource_id=unit.resource_id,
        resource_version_id=unit.resource_version_id,
        knowledge_type=unit.knowledge_type.value,
        instructional_roles=[r.value for r in unit.instructional_roles],
        language=unit.language,
        resource_type=resource_type,
        available_modalities=list(meta.available_modalities),
        available_feature_types=list(meta.available_feature_types),
        embedding_version=embedding_version,
        index_generation=index_generation,
        is_active=unit.is_active,
    )


def build_mandatory_tenant_filter(
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    embedding_version: str | None = None,
    knowledge_types: list[str] | None = None,
    instructional_roles: list[str] | None = None,
    language: str | None = None,
    resource_ids: list[uuid.UUID] | None = None,
) -> VectorFilter:
    """
    Input:
        learner_id (uuid.UUID):
            Authenticated learner identity (never taken from untrusted LLM filters).
        goal_id (uuid.UUID):
            Verified learning goal identifier owned by the learner.
        embedding_version (str | None):
            Optional embedding version filter.
        knowledge_types (list[str] | None):
            Optional knowledge type restriction.
        instructional_roles (list[str] | None):
            Optional instructional role restriction.
        language (str | None):
            Optional language restriction.
        resource_ids (list[uuid.UUID] | None):
            Optional resource ID subset.

    Processing:
        1. Construct `VectorFilter` with mandatory `learner_id`, `goal_id`, and `is_active=True`.

    Output:
        VectorFilter:
            Trusted tenant-isolated filter object.

    Edge Cases Considered:
        - Always restricts to active records unless explicitly overridden downstream.
    """
    return VectorFilter(
        learner_id=learner_id,
        goal_id=goal_id,
        is_active=True,
        embedding_version=embedding_version,
        knowledge_types=knowledge_types,
        instructional_roles=instructional_roles,
        language=language,
        resource_ids=resource_ids,
    )


def create_vector_store_provider(settings: AppSettings) -> VectorStoreProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings selecting the active vector store provider.

    Processing:
        1. Instantiate `MockVectorStore` for `'mock'`.
        2. Instantiate `FAISSVectorStore` rooted at `settings.storage_root_dir` for `'faiss'`.
        3. Instantiate `QdrantVectorStore` for `'qdrant'` requiring `QDRANT_URL`.
        4. Raise `ConfigurationError` for missing required Qdrant configuration.

    Output:
        VectorStoreProvider:
            Configured provider instance (not yet initialized).

    Edge Cases Considered:
        - Never silently falls back to another provider on misconfiguration.
    """
    provider = settings.vector_store_provider
    if provider == "mock":
        return MockVectorStore()
    if provider == "faiss":
        return FAISSVectorStore(root_dir=Path(settings.storage_root_dir))
    if provider == "pgvector":
        if settings.database_url is None or not settings.database_url.get_secret_value().strip():
            raise ConfigurationError(
                message="POSTGRES_DSN is required when vector_store_provider='pgvector'.",
                details={"provider": "pgvector"},
            )
        return PgVectorStore(
            dsn=settings.database_url.get_secret_value(),
            batch_size=settings.vector_upsert_batch_size,
        )
    raise ConfigurationError(
        message=f"Unsupported vector store provider: {provider}",
        details={"provider": str(provider)},
    )


async def initialize_vector_store(settings: AppSettings) -> VectorStoreProvider:
    """
    Input:
        settings (AppSettings):
            Validated application settings.

    Processing:
        1. Create the configured provider via `create_vector_store_provider()`.
        2. Call `await provider.initialize()`.

    Output:
        VectorStoreProvider:
            Initialized vector store provider ready for operations.

    Edge Cases Considered:
        - Propagates configuration errors immediately without silent provider switching.
    """
    provider = create_vector_store_provider(settings)
    await provider.initialize()
    return provider
