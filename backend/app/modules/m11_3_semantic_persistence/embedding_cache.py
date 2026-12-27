"""Version-aware embedding cache enforcing strict model and dimension compatibility."""

from __future__ import annotations

import hashlib
import math
import threading

from pydantic import BaseModel, Field


class EmbeddingRecord(BaseModel):
    """Single cached vector carrying full provider, model, version, and dimension identity."""

    provider: str
    model_name: str
    model_version: str
    dimension: int = Field(gt=0)
    content_hash: str
    vector: list[float]


def compute_content_hash(text: str) -> str:
    """
    Input:
        text (str): Input string to hash for cache identity.

    Processing:
        1. Compute SHA-256 hex digest of UTF-8 normalized text.

    Output:
        str: Stable 64-char SHA-256 hex digest.

    Edge Cases Considered:
        - Strips surrounding whitespace consistently.
    """
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def check_vector_compatibility(a: EmbeddingRecord, b: EmbeddingRecord) -> tuple[bool, str | None]:
    """
    Input:
        a (EmbeddingRecord): First embedding vector metadata.
        b (EmbeddingRecord): Second embedding vector metadata.

    Processing:
        1. Verify matching provider, model name, model version, and dimension.

    Output:
        tuple[bool, str | None]: `(is_compatible, incompatibility_reason)`.

    Edge Cases Considered:
        - Rejects mixing two different models even when both share `dimension == 768`.
    """
    if a.provider != b.provider or a.model_name != b.model_name:
        return False, (
            f"Incompatible embedding model ({a.provider}/{a.model_name} vs "
            f"{b.provider}/{b.model_name})."
        )
    if a.model_version != b.model_version:
        return False, f"Incompatible model version ({a.model_version} vs {b.model_version})."
    if a.dimension != b.dimension:
        return False, f"Dimension mismatch ({a.dimension} vs {b.dimension})."
    return True, None


def cosine_similarity(a: EmbeddingRecord, b: EmbeddingRecord) -> float:
    """
    Input:
        a (EmbeddingRecord): First vector record.
        b (EmbeddingRecord): Second vector record.

    Processing:
        1. Enforce `check_vector_compatibility()` first.
        2. Compute L2-normalized cosine similarity.

    Output:
        float: Cosine similarity in `[-1.0, 1.0]`.

    Edge Cases Considered:
        - Raises `ValueError` on incompatible models/dimensions or zero-norm vectors.
    """
    ok, reason = check_vector_compatibility(a, b)
    if not ok:
        raise ValueError(reason or "Incompatible vectors.")
    dot = sum(x * y for x, y in zip(a.vector, b.vector, strict=True))
    na = math.sqrt(sum(x * x for x in a.vector))
    nb = math.sqrt(sum(y * y for y in b.vector))
    if na <= 1e-12 or nb <= 1e-12:
        raise ValueError("Cannot compute cosine similarity for zero-norm vector.")
    return dot / (na * nb)


class VersionedEmbeddingCache:
    """Thread-safe cache keyed by `(provider, model, version, dimension, content_hash)`."""

    def __init__(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Initialize cache dictionary and hit/miss counters.

        Output:
            None.

        Edge Cases Considered:
            - Prevents cross-model vector collisions.
        """
        self._lock = threading.Lock()
        self._items: dict[tuple[str, str, str, int, str], EmbeddingRecord] = {}
        self.hits = 0
        self.misses = 0

    def get(
        self,
        provider: str,
        model_name: str,
        model_version: str,
        dimension: int,
        text: str,
    ) -> EmbeddingRecord | None:
        """
        Input:
            provider (str): Embedding provider identifier.
            model_name (str): Exact model name.
            model_version (str): Model version string.
            dimension (int): Expected vector dimension.
            text (str): Text whose embedding is requested.

        Processing:
            1. Lookup by full model-namespace key + SHA-256 content hash.

        Output:
            EmbeddingRecord | None: Cached record or `None` on miss.

        Edge Cases Considered:
            - Increments hit/miss telemetry accurately.
        """
        key = (provider, model_name, model_version, dimension, compute_content_hash(text))
        with self._lock:
            rec = self._items.get(key)
            if rec is not None:
                self.hits += 1
                return rec.model_copy(deep=True)
            self.misses += 1
            return None

    def put(self, record: EmbeddingRecord) -> None:
        """
        Input:
            record (EmbeddingRecord): Validated embedding vector record to cache.

        Processing:
            1. Store deep copy under full model-namespace key.

        Output:
            None.

        Edge Cases Considered:
            - Validates vector length equals declared `dimension`.
        """
        if len(record.vector) != record.dimension:
            raise ValueError(
                f"Vector length ({len(record.vector)}) != dimension ({record.dimension})."
            )
        key = (
            record.provider,
            record.model_name,
            record.model_version,
            record.dimension,
            record.content_hash,
        )
        with self._lock:
            self._items[key] = record.model_copy(deep=True)
