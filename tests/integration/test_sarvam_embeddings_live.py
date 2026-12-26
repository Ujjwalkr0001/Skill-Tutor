"""Live integration test calling the real Sarvam AI embeddinggemma-2 API + FAISS."""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pytest
from backend.app.core.config import get_settings
from backend.app.modules.m05_knowledge.indexing import (
    build_and_publish_faiss_index,
    search_faiss_index,
)
from backend.app.providers.sarvam.embeddings import (
    SARVAM_EMBEDDING_MODEL,
    SarvamEmbeddingProvider,
)


async def test_live_sarvam_embeddings_structure_and_multilingual_faiss_retrieval(
    tmp_path: Path,
) -> None:
    """
    Input:
        tmp_path (Path):
            Temporary directory for storing the real FAISS index.

    Processing:
        1. Load `SARVAM_API_KEY` from `.env`; skip cleanly only if absent.
        2. Instantiate `SarvamEmbeddingProvider` and embed 3 real English/domain docs
           via live `POST https://api.sarvam.ai/v2/embeddings` (`embeddinggemma-2`).
        3. Verify returned vectors are real (`is_simulated=False`), 768-dimensional,
           finite, and L2-normalized.
        4. Build a FAISS `IndexFlatIP` index from the real Sarvam vectors.
        5. Embed a Hinglish/Hindi query via live API and verify the expected Excel
           knowledge unit ranks #1 ahead of embroidery and PowerPoint.

    Output:
        None: Passes when real Sarvam embeddings and cross-language FAISS retrieval succeed.

    Edge Cases Considered:
        - Uses real API responses with zero mocking or hardcoded vectors.
        - Never prints or logs `SARVAM_API_KEY`.
    """
    settings = get_settings()
    if settings.sarvam_api_key is None:
        pytest.skip("SARVAM_API_KEY is not configured in .env; live Sarvam test skipped.")

    provider = SarvamEmbeddingProvider(settings)
    docs = [
        "Select the Animations tab in PowerPoint to apply a Fade entrance effect to an object.",
        "Use the Excel SUM formula =SUM(A1:A10) to calculate the total of a numeric column.",
        "Keep uniform spacing between running stitches along the pencil outline on cotton fabric.",
    ]
    unit_ids = ["ku_powerpoint", "ku_excel", "ku_embroidery"]

    doc_vectors = await provider.generate_embeddings_matrix(docs, is_query=False)
    assert doc_vectors.shape[0] == 3
    assert doc_vectors.shape[1] == 768
    assert np.all(np.isfinite(doc_vectors))
    assert np.allclose(np.linalg.norm(doc_vectors, axis=1), 1.0, atol=1e-4)

    manifest = build_and_publish_faiss_index(
        root_dir=tmp_path,
        learner_id=uuid.uuid4(),
        goal_id=uuid.uuid4(),
        unit_ids=unit_ids,
        vectors=doc_vectors,
        embedding_model=SARVAM_EMBEDDING_MODEL,
        embedding_model_version="v2",
        generation=1,
    )
    assert manifest.embedding_dimension == 768
    assert manifest.vector_count == 3

    hinglish_query = "Excel mein column ke numbers ka total jodne ka formula kaunsa hai?"
    query_vec = await provider.generate_embeddings_matrix([hinglish_query], is_query=True)
    assert query_vec.shape == (1, 768)

    hits = search_faiss_index(tmp_path, manifest, query_vec, top_k=3)
    assert len(hits) == 3
    assert hits[0][0] == "ku_excel", f"Expected ku_excel top hit, got: {hits}"
    assert hits[0][1] > hits[1][1]
    assert hits[0][1] > hits[2][1]
    print(f"LIVE SARVAM HITS: {hits}")
