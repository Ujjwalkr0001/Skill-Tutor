"""Live Sarvam AI Embeddings API provider (embeddinggemma-2 via /v2/embeddings)."""

from __future__ import annotations

import hashlib

import httpx
import numpy as np

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import (
    ConfigurationError,
    ProviderError,
    ProviderTimeoutError,
)
from backend.app.providers.interfaces.models import (
    EmbeddingRequest,
    EmbeddingResponse,
    ProviderMetadata,
)

SARVAM_EMBEDDINGS_URL = "https://api.sarvam.ai/v2/embeddings"
SARVAM_EMBEDDING_MODEL = "embeddinggemma-2"


class SarvamEmbeddingProvider:
    """Real HTTP provider for Sarvam AI `embeddinggemma-2` (768-dim unit vectors)."""

    def __init__(
        self,
        settings: AppSettings,
        model_name: str = SARVAM_EMBEDDING_MODEL,
        endpoint_url: str = SARVAM_EMBEDDINGS_URL,
    ) -> None:
        """
        Input:
            settings (AppSettings):
                Validated application settings containing `sarvam_api_key` and timeout.
            model_name (str):
                Sarvam embedding model identifier (verified: `'embeddinggemma-2'`).
            endpoint_url (str):
                Official Sarvam OpenAI-compatible embeddings endpoint URL.

        Processing:
            1. Validate that `settings.sarvam_api_key` is present and non-empty.
            2. Store API key privately, model identifier, endpoint URL, and timeout.

        Output:
            None: Initializes SarvamEmbeddingProvider.

        Edge Cases Considered:
            - Raises ConfigurationError immediately when `SARVAM_API_KEY` is missing.
            - Never logs or exposes the API key string.
        """
        if (
            settings.sarvam_api_key is None
            or not settings.sarvam_api_key.get_secret_value().strip()
        ):
            raise ConfigurationError(
                message="SARVAM_API_KEY is required for SarvamEmbeddingProvider.",
                details={"provider": "sarvam", "missing_setting": "SARVAM_API_KEY"},
            )
        self._api_key = settings.sarvam_api_key.get_secret_value().strip()
        self._model_name = model_name
        self._endpoint_url = endpoint_url
        self._timeout_seconds = settings.external_request_timeout_seconds
        self._cache: dict[str, list[float]] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    @property
    def provider_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the constant identifier `'sarvam'`.

        Output:
            str:
                Provider name string `'sarvam'`.

        Edge Cases Considered:
            - Matches Module 1 `EmbeddingProvider` Protocol contract.
        """
        return "sarvam"

    @property
    def model_name(self) -> str:
        """
        Input:
            None.

        Processing:
            1. Return the configured Sarvam embedding model slug.

        Output:
            str:
                Model identifier string (e.g., `'embeddinggemma-2'`).

        Edge Cases Considered:
            - Always reflects the actual model sent in API requests.
        """
        return self._model_name

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResponse:
        """
        Input:
            request (EmbeddingRequest):
                Typed request containing a non-empty list of input texts.

        Processing:
            1. Send POST request to `https://api.sarvam.ai/v2/embeddings` with
               `api-subscription-key` header and JSON body `{model, input}`.
            2. Map HTTP timeout errors to `ProviderTimeoutError`.
            3. Map non-200 or malformed JSON responses to `ProviderError` without
               leaking credentials.
            4. Sort returned embedding items by `index` and validate vector counts.

        Output:
            EmbeddingResponse:
                Real embedding vectors with `is_simulated=False` metadata.

        Edge Cases Considered:
            - Never exposes `SARVAM_API_KEY` in error messages.
            - Validates returned embedding count matches input count.
        """
        headers = {
            "Content-Type": "application/json",
            "api-subscription-key": self._api_key,
        }
        payload = {
            "model": self._model_name,
            "input": request.texts,
        }

        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(self._endpoint_url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                message="Sarvam embeddings request timed out.",
                details={"provider": "sarvam", "model": self._model_name},
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                message=f"Sarvam embeddings network error: {exc.__class__.__name__}",
                details={"provider": "sarvam", "model": self._model_name},
            ) from exc

        if response.status_code != 200:
            raise ProviderError(
                message=f"Sarvam embeddings API returned HTTP {response.status_code}.",
                details={
                    "provider": "sarvam",
                    "status_code": str(response.status_code),
                    "body_preview": response.text[:240],
                },
            )

        body = response.json()
        raw_items = body.get("data")
        if not isinstance(raw_items, list) or len(raw_items) != len(request.texts):
            raise ProviderError(
                message="Sarvam embeddings response structure was invalid or incomplete.",
                details={"provider": "sarvam", "model": self._model_name},
            )

        sorted_items = sorted(raw_items, key=lambda item: int(item.get("index", 0)))
        vectors: list[list[float]] = [
            [float(val) for val in item["embedding"]] for item in sorted_items
        ]
        dims = len(vectors[0]) if vectors else 0
        if dims <= 0:
            raise ProviderError(
                message="Sarvam embeddings returned empty vectors.",
                details={"provider": "sarvam", "model": self._model_name},
            )

        return EmbeddingResponse(
            embeddings=vectors,
            dimensions=dims,
            metadata=ProviderMetadata(
                provider_name=self.provider_name,
                model_name=self._model_name,
                is_simulated=False,
            ),
        )

    async def generate_embeddings_matrix(
        self,
        texts: list[str],
        is_query: bool = False,
    ) -> np.ndarray:
        """
        Input:
            texts (list[str]):
                Raw document or query texts to embed via Sarvam `embeddinggemma-2`.
            is_query (bool):
                When True, prepends the recommended query prefix; otherwise prepends
                the document prefix.

        Processing:
            1. Return empty float32 array when `texts` is empty.
            2. Apply EmbeddingGemma 2 task prefixes and check cache per text.
            3. Batch-fetch only cache misses via `self.embed()`.
            4. Stack results into a float32 L2-normalized matrix.

        Output:
            np.ndarray:
                2D L2-normalized float32 matrix of shape `(len(texts), dimensions)`.

        Edge Cases Considered:
            - Avoids duplicate paid API calls for identical texts via cache.
        """
        if not texts:
            return np.empty((0, 0), dtype=np.float32)

        prefixed = [
            (f"task: search result | query: {t}" if is_query else f"title: none | text: {t}")
            for t in texts
        ]
        keys = [
            hashlib.sha256(f"{self._model_name}:{p}".encode()).hexdigest() for p in prefixed
        ]

        missing_indices: list[int] = []
        missing_texts: list[str] = []
        for idx, key in enumerate(keys):
            if key in self._cache:
                self.cache_hits += 1
            else:
                self.cache_misses += 1
                missing_indices.append(idx)
                missing_texts.append(prefixed[idx])

        if missing_texts:
            resp = await self.embed(EmbeddingRequest(texts=missing_texts))
            for idx, vec in zip(missing_indices, resp.embeddings, strict=True):
                self._cache[keys[idx]] = vec

        matrix = np.array([self._cache[k] for k in keys], dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        return matrix / np.maximum(norms, 1e-12)
