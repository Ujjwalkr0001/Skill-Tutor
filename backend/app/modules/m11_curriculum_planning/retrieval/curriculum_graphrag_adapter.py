"""Lightweight source-grounded GraphRAG context adapter reusing M04/M05/M06 contracts."""

from __future__ import annotations

import hashlib

from backend.app.modules.m11_curriculum_planning.schemas import AcquisitionState
from pydantic import BaseModel, Field


class KnowledgeUnitSummary(BaseModel):
    """Lightweight representation of an ingested source-grounded chunk/knowledge unit."""

    knowledge_unit_id: str
    artifact_id: str
    candidate_id: str
    source_url: str
    excerpt: str


class GroundedCurriculumContext(BaseModel):
    """Bounded context handed to competency discovery and curriculum planning."""

    knowledge_units: list[KnowledgeUnitSummary] = Field(default_factory=list)
    graph_nodes_retrieved: int = 0
    graph_retrieval_status: str = "DEGRADED_OFFLINE"
    limitations: list[str] = Field(default_factory=list)


def chunk_acquired_content_to_knowledge_units(
    candidate_id: str,
    source_url: str,
    artifact_id: str,
    text: str,
    acquisition_state: AcquisitionState,
    chunk_size: int = 600,
) -> list[KnowledgeUnitSummary]:
    """
    Input:
        candidate_id (str): Source candidate identifier.
        source_url (str): Canonical source URL for provenance.
        artifact_id (str): Acquired artifact ID.
        text (str): Clean extracted instructional text.
        acquisition_state (AcquisitionState): Verified acquisition state.
        chunk_size (int): Maximum character length per chunk.

    Processing:
        1. Refuse to create knowledge units from metadata-only resources.
        2. Split clean text into bounded deterministic chunks with stable SHA-256 IDs.

    Output:
        list[KnowledgeUnitSummary]: Traceable knowledge unit summaries (max 4 per resource).

    Edge Cases Considered:
        - Returns empty list for `METADATA_ONLY`, `BLOCKED`, or blank text.
    """
    if acquisition_state != AcquisitionState.ACQUIRED or not text.strip():
        return []
    clean = " ".join(text.split())
    units: list[KnowledgeUnitSummary] = []
    for idx in range(0, min(len(clean), chunk_size * 4), chunk_size):
        piece = clean[idx : idx + chunk_size].strip()
        if len(piece) < 30:
            continue
        digest = hashlib.sha256(f"{artifact_id}:{idx}:{piece[:40]}".encode()).hexdigest()[:10]
        units.append(
            KnowledgeUnitSummary(
                knowledge_unit_id=f"ku_{digest}",
                artifact_id=artifact_id,
                candidate_id=candidate_id,
                source_url=source_url,
                excerpt=piece,
            )
        )
    return units


def build_grounded_curriculum_context(
    knowledge_units: list[KnowledgeUnitSummary],
    neo4j_available: bool = False,
) -> GroundedCurriculumContext:
    """
    Input:
        knowledge_units (list[KnowledgeUnitSummary]): Chunks derived from acquired content.
        neo4j_available (bool): Whether live Neo4j graph retrieval is active.

    Processing:
        1. Return bounded context reporting exact graph availability without fabricating nodes.

    Output:
        GroundedCurriculumContext: Honest retrieval context for downstream LLM planning.

    Edge Cases Considered:
        - Explicitly flags `DEGRADED_OFFLINE` when Neo4j graph retrieval is not attached.
    """
    limitations: list[str] = []
    if not neo4j_available:
        limitations.append(
            "Neo4j graph expansion not queried in offline planning run; "
            "using acquired source chunks only."
        )
    return GroundedCurriculumContext(
        knowledge_units=knowledge_units[:12],
        graph_nodes_retrieved=0,
        graph_retrieval_status="ACTIVE" if neo4j_available else "DEGRADED_OFFLINE",
        limitations=limitations,
    )
