"""FAISS CPU IndexFlatIP vector store with atomic persistence and stable ID mapping."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path

import numpy as np

from backend.app.core.exceptions import ValidationError
from backend.app.modules.m05_knowledge.enums import IndexStatus
from backend.app.modules.m05_knowledge.schemas import IndexManifest


def _file_checksum(path: Path) -> str:
    """
    Input:
        path (Path):
            Local path to an index file.

    Processing:
        1. Read bytes and compute SHA-256 hex digest.

    Output:
        str:
            64-character SHA-256 checksum.

    Edge Cases Considered:
        - Assumes caller created the file before hashing.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_and_publish_faiss_index(
    root_dir: Path,
    learner_id: uuid.UUID,
    goal_id: uuid.UUID,
    unit_ids: list[str],
    vectors: np.ndarray,
    embedding_model: str,
    embedding_model_version: str,
    generation: int,
) -> IndexManifest:
    """
    Input:
        root_dir (Path):
            Storage root directory under which `indexes/` resides.
        learner_id (uuid.UUID):
            Owning learner identifier (enforces per-learner/goal isolation).
        goal_id (uuid.UUID):
            Owning learning goal identifier.
        unit_ids (list[str]):
            Stable external `knowledge_unit_id` strings aligned with `vectors` rows.
        vectors (np.ndarray):
            L2-normalized float32 matrix of shape `(len(unit_ids), dim)`.
        embedding_model (str):
            Embedding model identifier stored in the manifest.
        embedding_model_version (str):
            Embedding model version stored in the manifest.
        generation (int):
            Monotonically increasing index generation number.

    Processing:
        1. Validate row count matches `len(unit_ids)`.
        2. Build an exact-search FAISS `IndexFlatIP` index (inner product = cosine
           similarity for L2-normalized vectors).
        3. Write index and ID mapping JSON to temporary files, then atomically replace
           final generation paths via `os.replace()`.
        4. Compute checksum and return `IndexManifest`.

    Output:
        IndexManifest:
            Published index generation metadata.

    Edge Cases Considered:
        - Isolates every learner/goal in its own dedicated FAISS index file.
        - Handles empty `unit_ids` by publishing a valid zero-vector index.
    """
    import faiss

    if vectors.shape[0] != len(unit_ids):
        raise ValidationError(
            message="Vector count must match unit_ids length.",
            details={"vectors": str(vectors.shape[0]), "unit_ids": str(len(unit_ids))},
        )

    dim = int(vectors.shape[1]) if vectors.ndim == 2 and vectors.shape[1] > 0 else 64
    index = faiss.IndexFlatIP(dim)
    if len(unit_ids) > 0:
        index.add(np.ascontiguousarray(vectors, dtype=np.float32))

    rel_dir = Path("indexes") / str(learner_id) / str(goal_id)
    abs_dir = root_dir.resolve() / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)

    final_index_path = abs_dir / f"gen_{generation}.faiss"
    final_ids_path = abs_dir / f"gen_{generation}_ids.json"
    tmp_index_path = abs_dir / f"gen_{generation}.faiss.tmp"
    tmp_ids_path = abs_dir / f"gen_{generation}_ids.json.tmp"

    faiss.write_index(index, str(tmp_index_path))
    tmp_ids_path.write_text(json.dumps(unit_ids), encoding="utf-8")

    os.replace(tmp_index_path, final_index_path)
    os.replace(tmp_ids_path, final_ids_path)

    checksum = _file_checksum(final_index_path)
    storage_key = str(rel_dir / f"gen_{generation}.faiss").replace("\\", "/")

    return IndexManifest(
        index_id=f"idx_{uuid.uuid4().hex[:14]}",
        learner_id=learner_id,
        goal_id=goal_id,
        index_type="text_flat_ip",
        embedding_model=embedding_model,
        embedding_model_version=embedding_model_version,
        embedding_dimension=dim,
        normalization_method="l2",
        generation=generation,
        vector_count=len(unit_ids),
        storage_key=storage_key,
        checksum=checksum,
        status=IndexStatus.PUBLISHED,
    )


def search_faiss_index(
    root_dir: Path,
    manifest: IndexManifest,
    query_vector: np.ndarray,
    top_k: int = 5,
) -> list[tuple[str, float]]:
    """
    Input:
        root_dir (Path):
            Storage root directory containing `indexes/`.
        manifest (IndexManifest):
            Published index generation manifest to query.
        query_vector (np.ndarray):
            L2-normalized float32 query vector of shape `(1, dim)`.
        top_k (int):
            Maximum number of hits to return.

    Processing:
        1. Resolve and validate index file checksum against `manifest.checksum`.
        2. Load FAISS index and external `unit_ids` JSON mapping.
        3. Execute exact inner-product search and map indices back to `knowledge_unit_id`.

    Output:
        list[tuple[str, float]]:
            Ranked list of `(knowledge_unit_id, cosine_similarity_score)`.

    Edge Cases Considered:
        - Returns empty list cleanly when `vector_count == 0`.
        - Raises ValidationError if index checksum fails (detects corruption).
    """
    if manifest.vector_count == 0:
        return []

    import faiss

    index_path = (root_dir.resolve() / manifest.storage_key).resolve()
    ids_path = index_path.with_name(index_path.stem + "_ids.json")

    if not index_path.is_file() or not ids_path.is_file():
        raise ValidationError(message="FAISS index files are missing.")

    if _file_checksum(index_path) != manifest.checksum:
        raise ValidationError(
            message="FAISS index checksum mismatch; index may be corrupted.",
            details={"index_id": manifest.index_id},
        )

    index = faiss.read_index(str(index_path))
    unit_ids: list[str] = json.loads(ids_path.read_text(encoding="utf-8"))

    k = min(max(1, top_k), len(unit_ids))
    scores, indices = index.search(np.ascontiguousarray(query_vector, dtype=np.float32), k)

    hits: list[tuple[str, float]] = []
    for score, idx in zip(scores[0].tolist(), indices[0].tolist(), strict=False):
        if 0 <= idx < len(unit_ids):
            hits.append((unit_ids[idx], round(float(score), 4)))
    return hits
