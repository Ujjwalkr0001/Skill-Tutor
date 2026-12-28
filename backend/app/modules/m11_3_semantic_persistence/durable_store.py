"""Durable Neon PostgreSQL persistence for curriculum plans and model-namespaced embeddings."""

from __future__ import annotations

import json
import time
from contextlib import asynccontextmanager
from typing import Any

import asyncpg


class NeonCurriculumStore:
    """Async PostgreSQL durable store with shared connection pool and learner isolation."""

    def __init__(self, postgres_dsn: str) -> None:
        """
        Input:
            postgres_dsn (str): Neon PostgreSQL connection string.

        Processing:
            1. Normalize DSN for `asyncpg` without logging credentials.
            2. Initialize lazy pool handle and component timing dict.

        Output:
            None.

        Edge Cases Considered:
            - Raises `ValueError` immediately on empty DSN when queried.
        """
        self._dsn = postgres_dsn.strip().replace("postgresql+asyncpg://", "postgresql://")
        self._pool: asyncpg.Pool | None = None
        self.last_timings: dict[str, Any] = {
            "conn_acquire_ms": 0.0,
            "sql_exec_ms": 0.0,
            "pool_reused": False,
        }

    async def init_pool(self, min_size: int = 1, max_size: int = 5) -> asyncpg.Pool:
        """
        Input:
            min_size (int): Minimum warm connections retained in pool.
            max_size (int): Maximum concurrent connections allowed.

        Processing:
            1. Create a bounded `asyncpg` pool with command/acquisition timeouts and
               inactive-connection recycling for Neon serverless stability.

        Output:
            asyncpg.Pool: Active shared connection pool.

        Edge Cases Considered:
            - Reuses existing pool if already initialized and open.
        """
        if not self._dsn:
            raise ValueError("POSTGRES_DSN is required for NeonCurriculumStore.")
        if self._pool is None:
            self._pool = await asyncpg.create_pool(
                self._dsn,
                min_size=min_size,
                max_size=max_size,
                timeout=4.0,
                command_timeout=4.0,
                max_inactive_connection_lifetime=120.0,
            )
        return self._pool

    async def close_pool(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Close the shared `asyncpg` pool cleanly if initialized.

        Output:
            None.

        Edge Cases Considered:
            - Safe idempotent no-op when pool is already closed or `None`.
        """
        if self._pool is not None:
            pool = self._pool
            self._pool = None
            await pool.close()

    @asynccontextmanager
    async def _acquire_conn(self) -> Any:
        """
        Input:
            None.

        Processing:
            1. Lazily initialize pool if needed and track cold vs warm acquisition time.

        Output:
            AsyncIterator[asyncpg.Connection]: Borrowed pooled connection.

        Edge Cases Considered:
            - Records `pool_reused=True` on warm borrows and `False` on initial cold pool creation.
        """
        was_warm = self._pool is not None
        t0 = time.perf_counter()
        pool = await self.init_pool()
        async with pool.acquire() as conn:
            self.last_timings["conn_acquire_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            self.last_timings["pool_reused"] = was_warm
            yield conn

    async def ensure_schema(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Create additive idempotent tables `m11_3_curriculum_plans` and
               `m11_3_embedding_records` (zero destructive migrations).

        Output:
            None.

        Edge Cases Considered:
            - Safe to invoke repeatedly across application restarts.
        """
        if not self._dsn:
            raise ValueError("POSTGRES_DSN is required for NeonCurriculumStore.")
        conn = await asyncpg.connect(self._dsn)
        try:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m11_3_curriculum_plans (
                    curriculum_id TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    curriculum_version INT NOT NULL,
                    target_skill TEXT NOT NULL,
                    payload_json JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE TABLE IF NOT EXISTS m11_3_embedding_records (
                    record_key TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    dimension INT NOT NULL,
                    content_hash TEXT NOT NULL,
                    vector_json JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE EXTENSION IF NOT EXISTS vector;
                CREATE TABLE IF NOT EXISTS m11_3_pgvectors (
                    vector_id TEXT PRIMARY KEY,
                    learner_id TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    resource_version INT NOT NULL DEFAULT 1,
                    knowledge_unit_id TEXT,
                    artifact_id TEXT,
                    modality TEXT NOT NULL DEFAULT 'text',
                    provider TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    content_text TEXT NOT NULL,
                    embedding vector(768) NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
        finally:
            await conn.close()

    async def upsert_pgvector(
        self,
        vector_id: str,
        learner_id: str,
        resource_id: str,
        provider: str,
        model_name: str,
        content_text: str,
        embedding: list[float],
        resource_version: int = 1,
        knowledge_unit_id: str | None = None,
        artifact_id: str | None = None,
        modality: str = "text",
    ) -> None:
        """
        Input:
            vector_id (str): Stable unique ID.
            learner_id (str): Owning learner ID.
            resource_id (str): Source resource ID.
            provider (str): Embedding provider identifier (e.g. `sarvam`).
            model_name (str): Exact model name (e.g. `embeddinggemma-2`).
            content_text (str): Text represented by the vector.
            embedding (list[float]): 768-dimensional float vector.
            resource_version (int): Source resource version.
            knowledge_unit_id (str | None): Linked M05 knowledge unit ID.
            artifact_id (str | None): Linked M04 source artifact ID.
            modality (str): Source modality tag.

        Processing:
            1. Validate exact 768-dim length before executing SQL.
            2. Upsert into `m11_3_pgvectors` using native `vector(768)` column type.

        Output:
            None.

        Edge Cases Considered:
            - Raises `ValueError` immediately if dimension != 768.
        """
        if len(embedding) != 768:
            raise ValueError(f"Expected 768-dim vector, got {len(embedding)}.")
        vec_lit = "[" + ",".join(f"{float(x):.8f}" for x in embedding) + "]"
        async with self._acquire_conn() as conn:
            await conn.execute(
                """
                INSERT INTO m11_3_pgvectors (
                    vector_id, learner_id, resource_id, resource_version,
                    knowledge_unit_id, artifact_id, modality, provider,
                    model_name, content_text, embedding
                )
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::vector)
                ON CONFLICT (vector_id) DO UPDATE SET
                    resource_version = EXCLUDED.resource_version,
                    content_text = EXCLUDED.content_text,
                    embedding = EXCLUDED.embedding,
                    updated_at = NOW();
                """,
                vector_id,
                learner_id,
                resource_id,
                resource_version,
                knowledge_unit_id,
                artifact_id,
                modality,
                provider,
                model_name,
                content_text,
                vec_lit,
            )

    async def search_pgvector(
        self,
        learner_id: str,
        query_embedding: list[float],
        provider: str,
        model_name: str,
        top_k: int = 5,
        modality: str | None = None,
        knowledge_unit_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Input:
            learner_id (str): Authenticated learner ID for ownership filtering.
            query_embedding (list[float]): 768-dim query vector.
            provider (str): Required compatible provider name.
            model_name (str): Required compatible model name.
            top_k (int): Maximum neighbors returned.
            modality (str | None): Optional modality filter.
            knowledge_unit_ids (list[str] | None): Optional authorized KU scope filter
                preventing cross-skill leakage under the same learner ID.

        Processing:
            1. Validate 768-dim vector length.
            2. Execute native PostgreSQL pgvector cosine similarity SQL (`1 - (embedding <=> $1)`).
            3. Enforce strict `learner_id`, `provider`, `model_name`, and optional KU scope.

        Output:
            list[dict[str, Any]]: Ranked records with cosine `score` and provenance IDs.

        Edge Cases Considered:
            - Never mixes vectors from different models, learners, or unrelated skills.
        """
        if len(query_embedding) != 768:
            raise ValueError(f"Expected 768-dim query vector, got {len(query_embedding)}.")
        vec_lit = "[" + ",".join(f"{float(x):.8f}" for x in query_embedding) + "]"
        rows = []
        scoped_kus = [k for k in (knowledge_unit_ids or []) if k]
        for attempt in range(2):
            try:
                async with self._acquire_conn() as conn:
                    t_sql = time.perf_counter()
                    clauses = [
                        "learner_id = $2",
                        "provider = $3",
                        "model_name = $4",
                    ]
                    params: list[Any] = [vec_lit, learner_id, provider, model_name]
                    if modality:
                        params.append(modality)
                        clauses.append(f"modality = ${len(params)}")
                    if scoped_kus:
                        params.append(scoped_kus)
                        clauses.append(f"knowledge_unit_id = ANY(${len(params)}::text[])")
                    params.append(top_k)
                    where_sql = " AND ".join(clauses)
                    rows = await conn.fetch(
                        f"""
                        SELECT vector_id, resource_id, resource_version, knowledge_unit_id,
                               artifact_id, modality, content_text,
                               (1 - (embedding <=> $1::vector)) AS score
                        FROM m11_3_pgvectors
                        WHERE {where_sql}
                        ORDER BY embedding <=> $1::vector ASC
                        LIMIT ${len(params)};
                        """,
                        *params,
                    )
                    self.last_timings["sql_exec_ms"] = round(
                        (time.perf_counter() - t_sql) * 1000, 2
                    )
                    break
            except (asyncpg.InterfaceError, asyncpg.ConnectionDoesNotExistError):
                await self.close_pool()
                if attempt == 1:
                    raise
        return [
            {
                "vector_id": r["vector_id"],
                "resource_id": r["resource_id"],
                "resource_version": r["resource_version"],
                "knowledge_unit_id": r["knowledge_unit_id"],
                "artifact_id": r["artifact_id"],
                "modality": r["modality"],
                "content_text": r["content_text"],
                "score": round(float(r["score"]), 4),
            }
            for r in rows
        ]

    async def delete_pgvector_by_resource(self, learner_id: str, resource_id: str) -> int:
        """
        Input:
            learner_id (str): Owning learner ID.
            resource_id (str): Resource whose stale vectors should be deleted.

        Processing:
            1. Delete matching learner-scoped rows from `m11_3_pgvectors`.

        Output:
            int: Number of deleted vector rows.

        Edge Cases Considered:
            - Safe no-op returning `0` when no rows match.
        """
        async with self._acquire_conn() as conn:
            res = await conn.execute(
                "DELETE FROM m11_3_pgvectors WHERE learner_id = $1 AND resource_id = $2;",
                learner_id,
                resource_id,
            )
            return int(res.split()[-1])

    async def upsert_curriculum_plan(
        self,
        curriculum_id: str,
        learner_id: str,
        curriculum_version: int,
        target_skill: str,
        payload: dict[str, Any],
    ) -> None:
        """
        Input:
            curriculum_id (str): Stable curriculum ID.
            learner_id (str): Owning learner ID.
            curriculum_version (int): Explicit version number.
            target_skill (str): Skill title.
            payload (dict[str, Any]): Serialized `PersonalizedCurriculumPlan` JSON dict.

        Processing:
            1. Execute idempotent `INSERT ... ON CONFLICT DO UPDATE` inside a transaction.

        Output:
            None.

        Edge Cases Considered:
            - Survives complete process restarts cleanly.
        """
        conn = await asyncpg.connect(self._dsn)
        try:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO m11_3_curriculum_plans
                        (curriculum_id, learner_id, curriculum_version, target_skill, payload_json)
                    VALUES ($1, $2, $3, $4, $5::jsonb)
                    ON CONFLICT (curriculum_id) DO UPDATE SET
                        curriculum_version = EXCLUDED.curriculum_version,
                        target_skill = EXCLUDED.target_skill,
                        payload_json = EXCLUDED.payload_json,
                        updated_at = NOW();
                    """,
                    curriculum_id,
                    learner_id,
                    curriculum_version,
                    target_skill,
                    json.dumps(payload),
                )
        finally:
            await conn.close()

    async def load_curriculum_plan(
        self,
        curriculum_id: str,
        learner_id: str,
    ) -> dict[str, Any] | None:
        """
        Input:
            curriculum_id (str): Curriculum identifier.
            learner_id (str): Requesting authenticated learner ID.

        Processing:
            1. Select row strictly matching BOTH `curriculum_id` AND `learner_id`.

        Output:
            dict[str, Any] | None: Persisted JSON payload if owned by learner, else `None`.

        Edge Cases Considered:
            - Prevents cross-learner access cleanly.
        """
        conn = await asyncpg.connect(self._dsn)
        try:
            row = await conn.fetchrow(
                """
                SELECT payload_json
                FROM m11_3_curriculum_plans
                WHERE curriculum_id = $1 AND learner_id = $2;
                """,
                curriculum_id,
                learner_id,
            )
            if not row:
                return None
            raw = row["payload_json"]
            return json.loads(raw) if isinstance(raw, str) else dict(raw)
        finally:
            await conn.close()

    async def delete_curriculum_plan(self, curriculum_id: str, learner_id: str) -> int:
        """
        Input:
            curriculum_id (str): Curriculum ID to remove.
            learner_id (str): Owning learner ID.

        Processing:
            1. Delete matching learner-owned row and return affected row count.

        Output:
            int: Number of deleted rows (`0` or `1`).

        Edge Cases Considered:
            - Safe cleanup for stale records and integration tests.
        """
        conn = await asyncpg.connect(self._dsn)
        try:
            res = await conn.execute(
                "DELETE FROM m11_3_curriculum_plans WHERE curriculum_id = $1 AND learner_id = $2;",
                curriculum_id,
                learner_id,
            )
            return int(res.split()[-1])
        finally:
            await conn.close()
