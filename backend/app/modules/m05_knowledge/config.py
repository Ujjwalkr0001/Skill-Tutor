"""Configuration parameters for Module 5 chunking, embeddings, and indexing."""

from __future__ import annotations

from pydantic import BaseModel, Field


class KnowledgeProcessingConfig(BaseModel):
    """Configurable thresholds and settings for Module 5 knowledge processing."""

    processing_version: str = Field(default="m05-v1.0.0")
    semantic_similarity_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    near_duplicate_threshold: float = Field(default=0.88, ge=0.0, le=1.0)
    contradiction_similarity_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    min_chunk_chars: int = Field(default=40, ge=1)
    max_chunk_chars: int = Field(default=1200, ge=50)
    embedding_batch_size: int = Field(default=32, ge=1, le=512)
    embedding_model_name: str = Field(default="mock-multilingual-v1")
    embedding_model_version: str = Field(default="1.0.0")
    embedding_dimension: int = Field(default=64, ge=4, le=4096)
    default_top_k: int = Field(default=5, ge=1, le=50)
