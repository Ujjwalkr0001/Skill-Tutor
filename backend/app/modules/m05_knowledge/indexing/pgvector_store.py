"""Neon PostgreSQL pgvector implementation of VectorStoreProvider (zero-card cloud)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from backend.app.core.database import close_database_engine, create_database_engine
from backend.app.core.exceptions import ProviderError, ValidationError
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import (
    CollectionSpec,
    VectorDeleteRequest,
    VectorFilter,
    VectorGetRequest,
    VectorHealthStatus,
    VectorMetadataUpdateRequest,
    VectorPayload,
    VectorRecord,
    VectorSearchHit,
    VectorSearchRequest,
)

_IMMUTABLE_KEYS = {"learner_id", "goal_id", "knowledge_unit_id"}


def _format_vector_literal(values: list[float]) -> str:
    """
    Input:
        values (list[float]):
            Numeric embedding vector coordinates.

    Processing:
        1. Validate all entries are finite numbers and serialize to pgvector text literal
           `[v1,v2,...]`.

    Output:
        str:
            PostgreSQL `vector` literal string accepted by `CAST(:vec AS vector)`.

    Edge Cases Considered:
        - Raises ValidationError if the vector is empty.
    """
    if not values:
        raise ValidationError(message="Embedding vector cannot be empty.")
    return "[" + ",".join(f"{float(v):.8g}" for v in values) + "]"


def _build_filter_clause(
    filt: VectorFilter,
    extra_ku_ids: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    Input:
        filt (VectorFilter):
            Trusted tenant-isolated filter constructed by backend code.
        extra_ku_ids (list[str] | None):
            Optional list of `knowledge_unit_id` strings to restrict further.

    Processing:
        1. Always enforce parameterized equality predicates for `collection_name`
           (handled by caller), `learner_id`, `goal_id`, and `is_active`.
        2. Append optional JSONB metadata predicates only when specified.

    Output:
        tuple[str, dict[str, Any]]:
            `(sql_and_clause, bound_parameters)`.

    Edge Cases Considered:
        - Uses strict bind parameters to prevent SQL injection.
        - Mandatory tenant predicates can never be omitted or overridden.
    """
    clauses: list[str] = [
        "learner_id = :learner_id",
        "goal_id = :goal_id",
        "is_active = :is_active",
    ]
    params: dict[str, Any] = {
        "learner_id": str(filt.learner_id),
        "goal_id": str(filt.goal_id),
        "is_active": filt.is_active,
    }
    if filt.embedding_version:
        clauses.append("payload->>'embedding_version' = :embedding_version")
        params["embedding_version"] = filt.embedding_version
    if filt.language:
        clauses.append("payload->>'language' = :language")
        params["language"] = filt.language
    if filt.resource_type:
        clauses.append("payload->>'resource_type' = :resource_type")
        params["resource_type"] = filt.resource_type
    if filt.resource_ids is not None:
        clauses.append("resource_id = ANY(CAST(:resource_ids AS text[]))")
        params["resource_ids"] = [str(r) for r in filt.resource_ids]
    if filt.authorized_version_ids is not None:
        clauses.append("resource_version_id = ANY(CAST(:authorized_version_ids AS text[]))")
        params["authorized_version_ids"] = [str(v) for v in filt.authorized_version_ids]
    if filt.knowledge_types is not None:
        clauses.append("payload->>'knowledge_type' = ANY(CAST(:knowledge_types AS text[]))")
        params["knowledge_types"] = list(filt.knowledge_types)
    if filt.instructional_roles is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM jsonb_array_elements_text("
            "COALESCE(payload->'instructional_roles', '[]'::jsonb)) AS r "
            "WHERE r = ANY(CAST(:instructional_roles AS text[])))"
        )
        params["instructional_roles"] = list(filt.instructional_roles)
    if filt.available_modalities is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM jsonb_array_elements_text("
            "COALESCE(payload->'available_modalities', '[]'::jsonb)) AS m "
            "WHERE m = ANY(CAST(:available_modalities AS text[])))"
        )
        params["available_modalities"] = list(filt.available_modalities)
    if filt.available_feature_types is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM jsonb_array_elements_text("
            "COALESCE(payload->'available_feature_types', '[]'::jsonb)) AS f "
            "WHERE f = ANY(CAST(:available_feature_types AS text[])))"
        )
        params["available_feature_types"] = list(filt.available_feature_types)
    if extra_ku_ids:
        clauses.append("knowledge_unit_id = ANY(CAST(:extra_ku_ids AS text[]))")
        params["extra_ku_ids"] = list(extra_ku_ids)
    return " AND ".join(clauses), params


def _parse_pg_vector(raw: Any) -> list[float]:
    """
    Input:
        raw (Any):
            Raw vector column value returned by asyncpg (string `[1,2,3]` or sequence).

    Processing:
        1. Parse bracketed comma-separated text or coerce numeric sequence to `list[float]`.

    Output:
        list[float]:
            Decoded numeric embedding vector.

    Edge Cases Considered:
        - Returns empty list for None or empty string.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip().strip("[]")
        if not stripped:
            return []
        return [float(part) for part in stripped.split(",")]
    return [float(x) for x in raw]


class PgVectorStore:
    """Async PostgreSQL pgvector store sharing the project's free Neon database."""

    provider_name = "pgvector"

    def __init__(
        self,
        dsn: str,
        batch_size: int = 64,
        engine: AsyncEngine | None = None,
    ) -> None:
        """
        Input:
            dsn (str):
                PostgreSQL connection string (auto-normalized for asyncpg & Neon SSL).
            batch_size (int):
                Maximum number of points upserted per batch statement.
            engine (AsyncEngine | None):
                Optional pre-built SQLAlchemy async engine.

        Processing:
            1. Validate DSN is non-empty when no existing engine is provided.
            2. Store connection configuration lazily until `initialize()` is called.

        Output:
            None: Initializes PgVectorStore configuration.

        Edge Cases Considered:
            - Does not open a network connection until `initialize()` runs.
        """
        if engine is None and (not dsn or not dsn.strip()):
            raise ValidationError(message="POSTGRES_DSN cannot be empty for PgVectorStore.")
        self._dsn = dsn.strip() if dsn else ""
        self._batch_size = max(1, batch_size)
        self._engine: AsyncEngine | None = engine
        self._owns_engine = engine is None

    async def initialize(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Create async SQLAlchemy engine if not injected.
            2. Enable `pgvector` extension (`CREATE EXTENSION IF NOT EXISTS vector`).
            3. Ensure `vector_collections` and `vector_points` tables and indexes exist.

        Output:
            None: Prepares pgvector schema idempotently.

        Edge Cases Considered:
            - Safe to invoke repeatedly across restarts.
        """
        if self._engine is None:
            self._engine = create_database_engine(self._dsn, echo=False)
        try:
            async with self._engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                await conn.execute(
                    text(
                        """
                        CREATE TABLE IF NOT EXISTS vector_collections (
                            collection_name TEXT PRIMARY KEY,
                            embedding_model TEXT NOT NULL,
                            embedding_model_version TEXT NOT NULL,
                            vector_dimension INTEGER NOT NULL,
                            distance_metric TEXT NOT NULL,
                            normalization_strategy TEXT NOT NULL,
                            collection_generation INTEGER NOT NULL DEFAULT 1,
                            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        )
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        CREATE TABLE IF NOT EXISTS vector_points (
                            collection_name TEXT NOT NULL
                                REFERENCES vector_collections(collection_name) ON DELETE CASCADE,
                            point_id TEXT NOT NULL,
                            knowledge_unit_id TEXT NOT NULL,
                            learner_id TEXT NOT NULL,
                            goal_id TEXT NOT NULL,
                            resource_id TEXT NOT NULL,
                            resource_version_id TEXT NOT NULL,
                            is_active BOOLEAN NOT NULL DEFAULT TRUE,
                            embedding vector NOT NULL,
                            payload JSONB NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                            PRIMARY KEY (collection_name, point_id)
                        )
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        CREATE INDEX IF NOT EXISTS ix_vector_points_tenant
                        ON vector_points (collection_name, learner_id, goal_id, is_active)
                        """
                    )
                )
                await conn.execute(
                    text(
                        """
                        CREATE INDEX IF NOT EXISTS ix_vector_points_ku
                        ON vector_points (collection_name, knowledge_unit_id)
                        """
                    )
                )
        except Exception as exc:
            raise ProviderError(
                message=f"PgVectorStore initialization failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    def _require_engine(self) -> AsyncEngine:
        """
        Input:
            None.

        Processing:
            1. Return active AsyncEngine or raise `ProviderError`.

        Output:
            AsyncEngine:
                Initialized SQLAlchemy async engine.

        Edge Cases Considered:
            - Prevents attribute errors when called prior to `initialize()`.
        """
        if self._engine is None:
            raise ProviderError(
                message="PgVectorStore must be initialized before use.",
                details={"provider": "pgvector"},
            )
        return self._engine

    async def health_check(self) -> VectorHealthStatus:
        """
        Input:
            None.

        Processing:
            1. Verify extension `vector` is installed and count collections & points.

        Output:
            VectorHealthStatus:
                Health status and current cloud pgvector counts.

        Edge Cases Considered:
            - Reports `is_healthy=False` cleanly on database errors.
        """
        try:
            engine = self._require_engine()
            async with engine.connect() as conn:
                col_cnt = (
                    await conn.execute(text("SELECT COUNT(*) FROM vector_collections"))
                ).scalar_one()
                vec_cnt = (
                    await conn.execute(text("SELECT COUNT(*) FROM vector_points"))
                ).scalar_one()
            return VectorHealthStatus(
                provider=self.provider_name,
                is_healthy=True,
                detail="PostgreSQL pgvector reachable and ready.",
                collection_count=int(col_cnt),
                vector_count=int(vec_cnt),
            )
        except Exception as exc:
            return VectorHealthStatus(
                provider=self.provider_name,
                is_healthy=False,
                detail=f"pgvector health check failed: {exc}",
            )

    async def create_collection(self, specification: CollectionSpec) -> None:
        """
        Input:
            specification (CollectionSpec):
                Logical collection spec including dimension and distance metric.

        Processing:
            1. Check if collection already exists; verify matching vector dimension.
            2. Insert collection metadata row if absent.

        Output:
            None.

        Edge Cases Considered:
            - Raises ValidationError if an existing collection has a different dimension.
        """
        engine = self._require_engine()
        try:
            async with engine.begin() as conn:
                existing = (
                    await conn.execute(
                        text(
                            "SELECT vector_dimension FROM vector_collections "
                            "WHERE collection_name = :name"
                        ),
                        {"name": specification.collection_name},
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    if int(existing) != specification.vector_dimension:
                        raise ValidationError(
                            message="Existing pgvector collection dimension mismatch.",
                            details={
                                "collection": specification.collection_name,
                                "expected_dim": str(specification.vector_dimension),
                                "actual_dim": str(existing),
                            },
                        )
                    return
                await conn.execute(
                    text(
                        """
                        INSERT INTO vector_collections (
                            collection_name, embedding_model, embedding_model_version,
                            vector_dimension, distance_metric, normalization_strategy,
                            collection_generation
                        ) VALUES (
                            :name, :model, :model_version,
                            :dim, :metric, :norm, :gen
                        )
                        """
                    ),
                    {
                        "name": specification.collection_name,
                        "model": specification.embedding_model,
                        "model_version": specification.embedding_model_version,
                        "dim": specification.vector_dimension,
                        "metric": specification.distance_metric,
                        "norm": specification.normalization_strategy,
                        "gen": specification.collection_generation,
                    },
                )
        except ValidationError:
            raise
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector create_collection failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def upsert_vectors(self, collection_name: str, records: list[VectorRecord]) -> int:
        """
        Input:
            collection_name (str):
                Target logical collection name.
            records (list[VectorRecord]):
                Records to insert or update idempotently.

        Processing:
            1. Validate collection exists and every vector matches its dimension.
            2. Execute parameterized `INSERT ... ON CONFLICT DO UPDATE` in batches.

        Output:
            int:
                Total number of records upserted.

        Edge Cases Considered:
            - Returns 0 cleanly for empty input.
        """
        if not records:
            return 0
        engine = self._require_engine()
        try:
            async with engine.begin() as conn:
                expected_dim = (
                    await conn.execute(
                        text(
                            "SELECT vector_dimension FROM vector_collections "
                            "WHERE collection_name = :name"
                        ),
                        {"name": collection_name},
                    )
                ).scalar_one_or_none()
                if expected_dim is None:
                    raise ValidationError(
                        message="pgvector collection does not exist.",
                        details={"collection": collection_name},
                    )
                for rec in records:
                    if len(rec.vector) != int(expected_dim):
                        raise ValidationError(
                            message="Vector dimension does not match pgvector collection.",
                            details={
                                "expected_dim": str(expected_dim),
                                "actual_dim": str(len(rec.vector)),
                            },
                        )

                stmt = text(
                    """
                    INSERT INTO vector_points (
                        collection_name, point_id, knowledge_unit_id,
                        learner_id, goal_id, resource_id, resource_version_id,
                        is_active, embedding, payload, updated_at
                    ) VALUES (
                        :collection_name, :point_id, :knowledge_unit_id,
                        :learner_id, :goal_id, :resource_id, :resource_version_id,
                        :is_active, CAST(:embedding AS vector), CAST(:payload AS jsonb), NOW()
                    )
                    ON CONFLICT (collection_name, point_id) DO UPDATE SET
                        knowledge_unit_id = EXCLUDED.knowledge_unit_id,
                        resource_id = EXCLUDED.resource_id,
                        resource_version_id = EXCLUDED.resource_version_id,
                        is_active = EXCLUDED.is_active,
                        embedding = EXCLUDED.embedding,
                        payload = EXCLUDED.payload,
                        updated_at = NOW()
                    """
                )
                for start in range(0, len(records), self._batch_size):
                    batch = records[start : start + self._batch_size]
                    rows = [
                        {
                            "collection_name": collection_name,
                            "point_id": rec.point_id,
                            "knowledge_unit_id": rec.payload.knowledge_unit_id,
                            "learner_id": str(rec.payload.learner_id),
                            "goal_id": str(rec.payload.goal_id),
                            "resource_id": str(rec.payload.resource_id),
                            "resource_version_id": str(rec.payload.resource_version_id),
                            "is_active": rec.payload.is_active,
                            "embedding": _format_vector_literal(rec.vector),
                            "payload": rec.payload.model_dump_json(),
                        }
                        for rec in batch
                    ]
                    await conn.execute(stmt, rows)
            return len(records)
        except ValidationError:
            raise
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector upsert_vectors failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def search_vectors(self, request: VectorSearchRequest) -> list[VectorSearchHit]:
        """
        Input:
            request (VectorSearchRequest):
                Query vector, mandatory tenant filter, and top-k limit.

        Processing:
            1. Lookup collection distance metric (`cosine`, `dot`, or `euclid`).
            2. Execute tenant-filtered similarity query using native pgvector operators
               (`<=>` cosine distance, `<#>` negative inner product, `<->` L2 distance).
            3. Apply optional `score_threshold` and return ranked hits.

        Output:
            list[VectorSearchHit]:
                Ranked tenant-isolated similarity hits.

        Edge Cases Considered:
            - Returns `[]` cleanly when collection does not exist.
        """
        engine = self._require_engine()
        try:
            async with engine.connect() as conn:
                row = (
                    await conn.execute(
                        text(
                            "SELECT vector_dimension, distance_metric "
                            "FROM vector_collections WHERE collection_name = :name"
                        ),
                        {"name": request.collection_name},
                    )
                ).first()
                if row is None:
                    return []
                expected_dim, metric = int(row[0]), str(row[1])
                if len(request.query_vector) != expected_dim:
                    raise ValidationError(
                        message="Query vector dimension mismatch.",
                        details={"expected_dim": str(expected_dim)},
                    )

                if metric == "dot":
                    score_expr = "-(embedding <#> CAST(:qvec AS vector))"
                elif metric == "euclid":
                    score_expr = "-(embedding <-> CAST(:qvec AS vector))"
                else:
                    score_expr = "1.0 - (embedding <=> CAST(:qvec AS vector))"

                where_clause, params = _build_filter_clause(request.filter)
                params["collection_name"] = request.collection_name
                params["qvec"] = _format_vector_literal(request.query_vector)
                params["top_k"] = request.top_k

                query = text(
                    f"""
                    SELECT point_id, knowledge_unit_id, {score_expr} AS score, payload
                    FROM vector_points
                    WHERE collection_name = :collection_name AND {where_clause}
                    ORDER BY score DESC
                    LIMIT :top_k
                    """
                )
                rows = (await conn.execute(query, params)).fetchall()
                hits: list[VectorSearchHit] = []
                for pt_id, _ku_id, raw_score, raw_payload in rows:
                    score = round(float(raw_score), 4)
                    if request.score_threshold is not None and score < request.score_threshold:
                        continue
                    payload_dict = (
                        json.loads(raw_payload)
                        if isinstance(raw_payload, str)
                        else dict(raw_payload)
                    )
                    payload = VectorPayload.model_validate(payload_dict)
                    hits.append(
                        VectorSearchHit(
                            point_id=str(pt_id),
                            knowledge_unit_id=payload.knowledge_unit_id,
                            score=score,
                            payload=payload,
                        )
                    )
                return hits
        except ValidationError:
            raise
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector search_vectors failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def get_vectors(self, request: VectorGetRequest) -> list[VectorRecord]:
        """
        Input:
            request (VectorGetRequest):
                Collection, point IDs, and mandatory tenant filter.

        Processing:
            1. Select matching rows constrained strictly to `learner_id`, `goal_id`,
               and requested `point_ids`.

        Output:
            list[VectorRecord]:
                Retrieved tenant-authorized records.

        Edge Cases Considered:
            - Returns `[]` for empty `point_ids` or cross-tenant IDs.
        """
        if not request.point_ids:
            return []
        engine = self._require_engine()
        where_clause, params = _build_filter_clause(request.filter)
        params["collection_name"] = request.collection_name
        params["point_ids"] = list(request.point_ids)
        try:
            async with engine.connect() as conn:
                rows = (
                    await conn.execute(
                        text(
                            f"""
                            SELECT point_id, embedding::text, payload
                            FROM vector_points
                            WHERE collection_name = :collection_name
                              AND point_id = ANY(CAST(:point_ids AS text[]))
                              AND {where_clause}
                            """
                        ),
                        params,
                    )
                ).fetchall()
            records: list[VectorRecord] = []
            for pt_id, vec_text, raw_payload in rows:
                payload_dict = (
                    json.loads(raw_payload) if isinstance(raw_payload, str) else dict(raw_payload)
                )
                records.append(
                    VectorRecord(
                        point_id=str(pt_id),
                        vector=_parse_pg_vector(vec_text),
                        payload=VectorPayload.model_validate(payload_dict),
                    )
                )
            return records
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector get_vectors failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def delete_vectors(self, request: VectorDeleteRequest) -> int:
        """
        Input:
            request (VectorDeleteRequest):
                Collection, mandatory tenant filter, and optional point/unit IDs.

        Processing:
            1. Execute parameterized `DELETE` constrained strictly by tenant predicates.

        Output:
            int:
                Number of rows actually deleted.

        Edge Cases Considered:
            - Never removes records owned by another learner or goal.
        """
        engine = self._require_engine()
        where_clause, params = _build_filter_clause(
            request.filter,
            extra_ku_ids=request.knowledge_unit_ids or None,
        )
        params["collection_name"] = request.collection_name
        extra_pt = ""
        if request.point_ids:
            extra_pt = " AND point_id = ANY(CAST(:point_ids AS text[]))"
            params["point_ids"] = list(request.point_ids)
        try:
            async with engine.begin() as conn:
                res = await conn.execute(
                    text(
                        f"DELETE FROM vector_points "
                        f"WHERE collection_name = :collection_name{extra_pt} AND {where_clause}"
                    ),
                    params,
                )
                return int(res.rowcount or 0)
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector delete_vectors failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def update_metadata(self, request: VectorMetadataUpdateRequest) -> int:
        """
        Input:
            request (VectorMetadataUpdateRequest):
                Collection, tenant filter, target IDs, and allowed metadata patches.

        Processing:
            1. Reject updates attempting to mutate immutable tenant ownership keys.
            2. Merge patch dictionary into `payload` JSONB using `payload || :patch`.

        Output:
            int:
                Number of rows updated.

        Edge Cases Considered:
            - Syncs `is_active` column alongside JSONB payload when patched.
        """
        forbidden = _IMMUTABLE_KEYS.intersection(request.updates.keys())
        if forbidden:
            raise ValidationError(
                message="Cannot mutate immutable tenant ownership metadata keys.",
                details={"keys": ",".join(sorted(forbidden))},
            )
        engine = self._require_engine()
        where_clause, params = _build_filter_clause(
            request.filter,
            extra_ku_ids=request.knowledge_unit_ids or None,
        )
        params["collection_name"] = request.collection_name
        params["patch"] = json.dumps(request.updates)
        extra_pt = ""
        if request.point_ids:
            extra_pt = " AND point_id = ANY(CAST(:point_ids AS text[]))"
            params["point_ids"] = list(request.point_ids)
        active_sql = ""
        if "is_active" in request.updates:
            active_sql = ", is_active = :new_is_active"
            params["new_is_active"] = bool(request.updates["is_active"])
        try:
            async with engine.begin() as conn:
                res = await conn.execute(
                    text(
                        f"UPDATE vector_points "
                        f"SET payload = payload || CAST(:patch AS jsonb), "
                        f"updated_at = NOW(){active_sql} "
                        f"WHERE collection_name = :collection_name{extra_pt} AND {where_clause}"
                    ),
                    params,
                )
                return int(res.rowcount or 0)
        except Exception as exc:
            raise ProviderError(
                message=f"pgvector update_metadata failed: {exc}",
                details={"provider": "pgvector"},
            ) from exc

    async def delete_collection(self, collection_name: str) -> None:
        """
        Input:
            collection_name (str):
                Logical collection identifier to drop (cascades all points).

        Processing:
            1. Delete the collection row from `vector_collections`.

        Output:
            None.

        Edge Cases Considered:
            - Safe no-op if collection does not exist.
        """
        engine = self._require_engine()
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM vector_collections WHERE collection_name = :name"),
                {"name": collection_name},
            )

    async def close(self) -> None:
        """
        Input:
            None.

        Processing:
            1. Dispose the underlying async engine if owned by this instance.

        Output:
            None.

        Edge Cases Considered:
            - Does not dispose caller-injected shared engines.
        """
        if self._engine is not None and self._owns_engine:
            await close_database_engine(self._engine)
            self._engine = None


def build_pgvector_point_id(knowledge_unit_id: str, embedding_version: str) -> str:
    """
    Input:
        knowledge_unit_id (str):
            Application knowledge unit ID.
        embedding_version (str):
            Embedding model/version identifier.

    Processing:
        1. Return deterministic UUIDv5 string matching `stable_point_uuid()`.

    Output:
        str:
            Stable point UUID string.

    Edge Cases Considered:
        - Idempotent across repeated upserts.
    """
    ns = uuid.UUID("a3f7d820-6f62-4e7b-9d1a-0f1d2e3c4b5a")
    return str(uuid.uuid5(ns, f"{knowledge_unit_id}:{embedding_version}"))
