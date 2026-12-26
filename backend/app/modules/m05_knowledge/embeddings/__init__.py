"""Embedding normalization, caching, and deterministic offline embedding provider."""

from __future__ import annotations

import hashlib

import numpy as np

from backend.app.core.exceptions import ValidationError


def normalize_embeddings(embeddings: np.ndarray) -> np.ndarray:
    """
    Input:
        embeddings (np.ndarray):
            Two-dimensional floating-point array of shape `(n_vectors, dim)`.

    Processing:
        1. Validate input is a 2D numeric array with non-empty shape.
        2. Convert to float32 and reject NaN or infinite values.
        3. Compute row-wise L2 norms and reject zero-norm vectors.
        4. Divide each vector by its L2 norm and return the normalized array.

    Output:
        np.ndarray:
            Float32 L2-normalized embedding matrix with identical shape.

    Edge Cases Considered:
        - Empty arrays return an empty float32 array cleanly.
        - Non-2D arrays, NaN/inf values, and zero-norm rows raise ValidationError.
    """
    if embeddings.size == 0:
        return np.empty((0, 0), dtype=np.float32)

    if embeddings.ndim != 2:
        raise ValidationError(
            message="Embeddings array must be two-dimensional.",
            details={"ndim": str(embeddings.ndim)},
        )

    arr = embeddings.astype(np.float32, copy=False)
    if not np.all(np.isfinite(arr)):
        raise ValidationError(
            message="Embeddings contain NaN or infinite values.",
            details={"embeddings": "non_finite"},
        )

    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if np.any(norms == 0.0):
        raise ValidationError(
            message="Cannot L2-normalize a zero-norm embedding vector.",
            details={"embeddings": "zero_norm"},
        )
    return arr / norms


class DeterministicEmbeddingService:
    """Offline deterministic token-hash embedding provider with LRU-style dict cache."""

    def __init__(
        self,
        model_name: str = "mock-multilingual-v1",
        model_version: str = "1.0.0",
        dimension: int = 64,
    ) -> None:
        """
        Input:
            model_name (str):
                Configured embedding model identifier.
            model_version (str):
                Version tag used for cache scoping and index manifest tracking.
            dimension (int):
                Fixed output vector dimensionality.

        Processing:
            1. Store model metadata and initialize an empty in-memory cache.

        Output:
            None: Initializes DeterministicEmbeddingService.

        Edge Cases Considered:
            - Clearly tagged as offline deterministic mock; does not claim neural semantics.
        """
        self.model_name = model_name
        self.model_version = model_version
        self.dimension = dimension
        self._cache: dict[str, np.ndarray] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    def _embed_single(self, text: str) -> np.ndarray:
        """
        Input:
            text (str):
                Normalized input string to embed.

        Processing:
            1. Check cache keyed by `(model_name, model_version, sha256(text))`.
            2. On miss, compute a deterministic bag-of-tokens signed projection vector
               of length `self.dimension` (ensuring a non-zero norm).
            3. Store and return the cached vector.

        Output:
            np.ndarray:
                1D float32 embedding vector of length `self.dimension`.

        Edge Cases Considered:
            - Empty/whitespace input produces a deterministic unit fallback vector.
        """
        cache_key = f"{self.model_name}:{self.model_version}:{text}".encode()
        digest = hashlib.sha256(cache_key).hexdigest()
        if digest in self._cache:
            self.cache_hits += 1
            return self._cache[digest]

        self.cache_misses += 1
        vec = np.zeros(self.dimension, dtype=np.float32)
        tokens = text.lower().split()
        if not tokens:
            vec[0] = 1.0
        else:
            for tok in tokens:
                h = int(hashlib.blake2b(tok.encode(), digest_size=8).hexdigest(), 16)
                idx = h % self.dimension
                sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
                vec[idx] += sign

        if float(np.linalg.norm(vec)) == 0.0:
            vec[0] = 1.0

        self._cache[digest] = vec
        return vec

    def generate_embeddings(self, texts: list[str]) -> np.ndarray:
        """
        Input:
            texts (list[str]):
                Ordered list of text inputs to embed.

        Processing:
            1. Return empty `(0, dimension)` array if `texts` is empty.
            2. Embed each text using cache-backed `_embed_single()`.
            3. Stack and L2-normalize using `normalize_embeddings()`.

        Output:
            np.ndarray:
                2D L2-normalized float32 matrix of shape `(len(texts), self.dimension)`.

        Edge Cases Considered:
            - Handles empty input lists cleanly.
        """
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        matrix = np.vstack([self._embed_single(t) for t in texts])
        return normalize_embeddings(matrix)
