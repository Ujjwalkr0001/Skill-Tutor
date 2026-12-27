"""Configuration and disabled-by-default flags for Module 11.3."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class Module113Config(BaseModel):
    """Feature flags and bounds for Sarvam embeddings, GraphRAG, and Neon persistence."""

    sarvam_embeddings_enabled: bool = False
    source_grounded_graphrag_enabled: bool = False
    durable_curriculum_persistence_enabled: bool = False
    max_graph_hops: int = Field(default=2, ge=1, le=4)
    max_neighbors_per_node: int = Field(default=5, ge=1, le=20)
    embedding_model_name: str = "embeddinggemma-2"
    embedding_model_version: str = "v2"
    embedding_dimension: int = 768
    postgres_dsn: str = ""
    neo4j_uri: str = ""
    neo4j_username: str = ""
    neo4j_password: str = ""
    neo4j_database: str = "neo4j"


def _flag(name: str) -> bool:
    """
    Input:
        name (str): Environment variable name.

    Processing:
        1. Parse common truthy values case-insensitively.

    Output:
        bool: Flag value (defaults to `False`).

    Edge Cases Considered:
        - Missing or blank env vars always return `False`.
    """
    return os.getenv(name, "false").strip().lower() in {"1", "true", "yes", "on"}


def load_module_11_3_config() -> Module113Config:
    """
    Input:
        None (reads optional environment variables).

    Processing:
        1. Load disabled-by-default M11.3 feature flags.
        2. Load Neon DSN and Neo4j credentials without printing secrets.

    Output:
        Module113Config: Validated immutable settings.

    Edge Cases Considered:
        - Automatically normalizes `postgresql+asyncpg://` to `postgresql://` for `asyncpg`.
    """
    raw_dsn = os.getenv("POSTGRES_DSN", "").strip()
    dsn = raw_dsn.replace("postgresql+asyncpg://", "postgresql://")
    return Module113Config(
        sarvam_embeddings_enabled=_flag("SARVAM_EMBEDDINGS_ENABLED"),
        source_grounded_graphrag_enabled=_flag("SOURCE_GROUNDED_GRAPHRAG_ENABLED"),
        durable_curriculum_persistence_enabled=_flag("DURABLE_CURRICULUM_PERSISTENCE_ENABLED"),
        postgres_dsn=dsn,
        neo4j_uri=os.getenv("NEO4J_URI", "").strip(),
        neo4j_username=os.getenv("NEO4J_USERNAME", "").strip(),
        neo4j_password=os.getenv("NEO4J_PASSWORD", "").strip(),
        neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j").strip(),
    )
