"""Unit tests for Module 11.3 versioned embedding cache, compatibility, and GraphRAG bounds."""

from __future__ import annotations

import pytest
from backend.app.modules.m11_3_semantic_persistence.config import Module113Config
from backend.app.modules.m11_3_semantic_persistence.embedding_cache import (
    EmbeddingRecord,
    VersionedEmbeddingCache,
    check_vector_compatibility,
    compute_content_hash,
    cosine_similarity,
)
from backend.app.modules.m11_3_semantic_persistence.semantic_graph_expander import (
    expand_procedural_graph_bounded,
)


def test_embedding_cache_reuse_and_model_incompatibility() -> None:
    """
    Input:
        Two 768-dim vectors from incompatible model names and one cached Sarvam record.

    Processing:
        1. Store and retrieve vector confirming cache hit count increments.
        2. Verify `check_vector_compatibility()` rejects mixing different model names
           even when both have identical dimension.
        3. Verify `cosine_similarity()` raises `ValueError` on incompatible records.
        4. Verify dimension validation rejects mismatched vector length.

    Output:
        None (asserts strict model-namespace safety).

    Edge Cases Considered:
        - Prevents silent vector-space corruption across model upgrades.
    """
    cache = VersionedEmbeddingCache()
    text = "Learn embroidery"
    rec = EmbeddingRecord(
        provider="sarvam",
        model_name="embeddinggemma-2",
        model_version="v2",
        dimension=3,
        content_hash=compute_content_hash(text),
        vector=[1.0, 0.0, 0.0],
    )
    assert cache.get("sarvam", "embeddinggemma-2", "v2", 3, text) is None
    cache.put(rec)
    hit = cache.get("sarvam", "embeddinggemma-2", "v2", 3, text)
    assert hit is not None and cache.hits == 1 and cache.misses == 1

    other = EmbeddingRecord(
        provider="local",
        model_name="e5-multilingual",
        model_version="v1",
        dimension=3,
        content_hash=compute_content_hash(text),
        vector=[0.0, 1.0, 0.0],
    )
    ok, reason = check_vector_compatibility(rec, other)
    assert not ok and reason is not None
    with pytest.raises(ValueError):
        cosine_similarity(rec, other)

    bad_dim = EmbeddingRecord(
        provider="sarvam",
        model_name="embeddinggemma-2",
        model_version="v2",
        dimension=4,
        content_hash=compute_content_hash("x"),
        vector=[1.0, 0.0],
    )
    with pytest.raises(ValueError):
        cache.put(bad_dim)


def test_graph_expander_reports_degraded_offline_honestly() -> None:
    """
    Input:
        `Module113Config` without Neo4j credentials.

    Processing:
        1. Call `expand_procedural_graph_bounded()`.
        2. Verify explicit `DEGRADED_OFFLINE` status with zero fabricated nodes.

    Output:
        None (asserts honest failure reporting).

    Edge Cases Considered:
        - Never invents graph nodes when Neo4j is unconfigured or paused.
    """
    res = expand_procedural_graph_bounded(Module113Config(), ["embroidery"], "L1")
    assert res.status == "DEGRADED_OFFLINE"
    assert res.nodes == []
    assert res.relationships == []
