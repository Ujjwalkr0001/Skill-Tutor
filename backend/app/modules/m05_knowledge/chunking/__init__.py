"""Context-aware semantic and procedure-aware chunking for Module 5."""

from __future__ import annotations

import uuid

import numpy as np

from backend.app.modules.m04_ingestion.schemas import SourceArtifact
from backend.app.modules.m05_knowledge.config import KnowledgeProcessingConfig
from backend.app.modules.m05_knowledge.enums import KnowledgeType
from backend.app.modules.m05_knowledge.normalization import normalize_source_artifact
from backend.app.modules.m05_knowledge.schemas import KnowledgeChunk


def detect_semantic_boundaries(
    embeddings: np.ndarray,
    similarity_threshold: float = 0.45,
) -> list[int]:
    """
    Input:
        embeddings (np.ndarray):
            2D array of L2-normalized segment embeddings `(num_segments, dim)`.
        similarity_threshold (float):
            Cosine similarity cutoff below which a topic boundary is recorded.

    Processing:
        1. Validate there are at least 2 segment embeddings.
        2. Compute dot-product cosine similarity between consecutive embeddings.
        3. Record indices `i + 1` where similarity drops below `similarity_threshold`.

    Output:
        list[int]:
            Sorted list of segment indices marking candidate semantic chunk starts.

    Edge Cases Considered:
        - Returns empty list for 0 or 1 segments.
    """
    if embeddings.ndim != 2 or embeddings.shape[0] < 2:
        return []
    boundaries: list[int] = []
    for idx in range(embeddings.shape[0] - 1):
        sim = float(np.dot(embeddings[idx], embeddings[idx + 1]))
        if sim < similarity_threshold:
            boundaries.append(idx + 1)
    return boundaries


def enrich_chunk_context(
    chunk_text: str,
    skill_name: str | None = None,
    section_title: str | None = None,
    chunk_type: KnowledgeType = KnowledgeType.EXPLANATION,
) -> str:
    """
    Input:
        chunk_text (str):
            Normalized instructional text of the chunk.
        skill_name (str | None):
            Optional learning-goal skill name.
        section_title (str | None):
            Optional parent section title.
        chunk_type (KnowledgeType):
            Semantic type of the chunk.

    Processing:
        1. Prepend lightweight factual context headers (skill, section, type)
           without introducing unsupported claims.

    Output:
        str:
            Context-enriched text suitable for semantic embedding input.

    Edge Cases Considered:
        - Original source text remains stored separately on KnowledgeChunk.
    """
    header_parts: list[str] = []
    if skill_name:
        header_parts.append(f"Skill: {skill_name}")
    if section_title:
        header_parts.append(f"Section: {section_title}")
    header_parts.append(f"Type: {chunk_type.value}")
    return "\n".join(header_parts) + "\n\n" + chunk_text


def create_knowledge_chunks(
    artifacts: list[SourceArtifact],
    config: KnowledgeProcessingConfig | None = None,
    skill_name: str | None = None,
) -> list[KnowledgeChunk]:
    """
    Input:
        artifacts (list[SourceArtifact]):
            Ordered Module 4 SourceArtifacts belonging to a single resource version.
        config (KnowledgeProcessingConfig | None):
            Optional chunking configuration.
        skill_name (str | None):
            Optional skill name used for factual context enrichment.

    Processing:
        1. Normalize each artifact preserving original text, negations, formulas, and code.
        2. Skip empty artifacts cleanly.
        3. Classify procedural step vs warning vs formula vs explanation chunk types.
        4. Link sequential chunks via `previous_chunk_id` and `next_chunk_id`.
        5. Group under a synthetic parent chunk ID for broader context retrieval.

    Output:
        list[KnowledgeChunk]:
            Ordered, provenance-linked semantic and procedure-aware chunks.

    Edge Cases Considered:
        - Returns empty list when no non-empty artifacts are supplied.
        - Never strips warnings, negations, or formulas.
    """
    cfg = config or KnowledgeProcessingConfig()
    if not artifacts:
        return []

    parent_id = f"chunk_parent_{uuid.uuid4().hex[:10]}"
    chunks: list[KnowledgeChunk] = []

    for art in artifacts:
        original, normalized = normalize_source_artifact(art)
        if not normalized:
            continue

        lowered = normalized.lower()
        if any(w in lowered for w in ("warning", "caution", "avoid", "do not", "never")):
            ctype = KnowledgeType.SAFETY_WARNING
        elif "=" in normalized and any(fn in normalized.upper() for fn in ("SUM(", "IF(", "AVG(")):
            ctype = KnowledgeType.FORMULA
        elif art.artifact_type in ("markdown_step", "transcript_segment"):
            ctype = KnowledgeType.PROCEDURAL_STEP
        else:
            ctype = KnowledgeType.EXPLANATION

        chunk_id = f"chunk_{len(chunks) + 1:04d}_{uuid.uuid4().hex[:6]}"
        enriched = enrich_chunk_context(
            chunk_text=normalized[: cfg.max_chunk_chars],
            skill_name=skill_name,
            chunk_type=ctype,
        )
        chunks.append(
            KnowledgeChunk(
                chunk_id=chunk_id,
                resource_id=art.resource_id,
                resource_version_id=art.resource_version_id,
                chunk_type=ctype,
                original_text=original,
                normalized_text=normalized,
                enriched_text=enriched,
                parent_chunk_id=parent_id,
                source_artifact_ids=[art.artifact_id],
                source_locators=[art.source_locator],
                page_number=art.page_number,
                start_timestamp_ms=art.start_timestamp_ms,
                end_timestamp_ms=art.end_timestamp_ms,
            )
        )

    for idx, chunk in enumerate(chunks):
        if idx > 0:
            chunk.previous_chunk_id = chunks[idx - 1].chunk_id
        if idx < len(chunks) - 1:
            chunk.next_chunk_id = chunks[idx + 1].chunk_id

    return chunks
