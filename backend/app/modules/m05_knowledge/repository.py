"""Async SQLAlchemy repository for Module 5 knowledge units, manifests, and change sets."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m05_knowledge.models import (
    IndexManifestRecord,
    KnowledgeChangeSetRecord,
    KnowledgeUnitRecord,
)
from backend.app.modules.m05_knowledge.schemas import (
    IndexManifest,
    KnowledgeChangeSet,
    MultimodalKnowledgeUnit,
)


class KnowledgeRepository:
    """Data-access layer strictly scoping all knowledge operations by learner and goal."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.

        Processing:
            1. Store session reference.

        Output:
            None: Initializes KnowledgeRepository.

        Edge Cases Considered:
            - Supports both PostgreSQL and SQLite async test sessions.
        """
        self._session = session

    async def list_active_units_for_goal(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> list[MultimodalKnowledgeUnit]:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Select all active `KnowledgeUnitRecord` rows matching learner and goal.
            2. Deserialize each JSON payload into `MultimodalKnowledgeUnit`.

        Output:
            list[MultimodalKnowledgeUnit]:
                Active knowledge units owned by the learner for this goal.

        Edge Cases Considered:
            - Excludes invalidated/inactive units (`is_active == False`).
        """
        stmt = (
            select(KnowledgeUnitRecord)
            .where(
                KnowledgeUnitRecord.learner_id == learner_id,
                KnowledgeUnitRecord.goal_id == goal_id,
                KnowledgeUnitRecord.is_active.is_(True),
            )
            .order_by(KnowledgeUnitRecord.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [MultimodalKnowledgeUnit.model_validate(row.payload) for row in rows]

    async def get_unit_by_id(
        self,
        learner_id: uuid.UUID,
        knowledge_unit_id: str,
    ) -> MultimodalKnowledgeUnit | None:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner ID enforcing ownership.
            knowledge_unit_id (str):
                Target knowledge unit identifier.

        Processing:
            1. Query `knowledge_units` filtered by ID, learner_id, and `is_active=True`.

        Output:
            MultimodalKnowledgeUnit | None:
                Matching active unit or None.

        Edge Cases Considered:
            - Never returns units owned by another learner or invalidated units.
        """
        stmt = select(KnowledgeUnitRecord).where(
            KnowledgeUnitRecord.knowledge_unit_id == knowledge_unit_id,
            KnowledgeUnitRecord.learner_id == learner_id,
            KnowledgeUnitRecord.is_active.is_(True),
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return MultimodalKnowledgeUnit.model_validate(row.payload) if row else None

    async def get_latest_manifest(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> IndexManifest | None:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner ID.
            goal_id (uuid.UUID):
                Target learning goal ID.

        Processing:
            1. Query the highest `generation` published manifest for learner and goal.

        Output:
            IndexManifest | None:
                Latest published IndexManifest or None.

        Edge Cases Considered:
            - Returns None if no FAISS index has been published yet.
        """
        stmt = (
            select(IndexManifestRecord)
            .where(
                IndexManifestRecord.learner_id == learner_id,
                IndexManifestRecord.goal_id == goal_id,
                IndexManifestRecord.status == "PUBLISHED",
            )
            .order_by(IndexManifestRecord.generation.desc())
            .limit(1)
        )
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        return IndexManifest(
            index_id=row.index_id,
            learner_id=row.learner_id,
            goal_id=row.goal_id,
            index_type=row.index_type,
            embedding_model=row.embedding_model,
            embedding_model_version="1.0.0",
            embedding_dimension=row.embedding_dimension,
            generation=row.generation,
            vector_count=row.vector_count,
            storage_key=row.storage_key,
            checksum=row.checksum,
            status=row.status,  # type: ignore[arg-type]
        )

    async def persist_knowledge_batch(
        self,
        new_units: list[MultimodalKnowledgeUnit],
        manifest: IndexManifest,
        change_set: KnowledgeChangeSet,
    ) -> None:
        """
        Input:
            new_units (list[MultimodalKnowledgeUnit]):
                Newly created knowledge units to insert.
            manifest (IndexManifest):
                Newly published FAISS index manifest.
            change_set (KnowledgeChangeSet):
                Durable incremental change set event.

        Processing:
            1. Insert all `KnowledgeUnitRecord` rows.
            2. Insert `IndexManifestRecord` and `KnowledgeChangeSetRecord`.
            3. Commit atomically.

        Output:
            None: Persists batch and rolls back on failure.

        Edge Cases Considered:
            - Rolls back cleanly if any insert fails.
        """
        try:
            for unit in new_units:
                self._session.add(
                    KnowledgeUnitRecord(
                        knowledge_unit_id=unit.knowledge_unit_id,
                        learner_id=unit.learner_id,
                        goal_id=unit.goal_id,
                        resource_id=unit.resource_id,
                        resource_version_id=unit.resource_version_id,
                        knowledge_type=unit.knowledge_type.value,
                        title=unit.title,
                        content_hash=unit.content_hash,
                        normalized_text=unit.normalized_text,
                        is_active=True,
                        payload=unit.model_dump(mode="json"),
                        processing_version=unit.processing_version,
                    )
                )
            self._session.add(
                IndexManifestRecord(
                    index_id=manifest.index_id,
                    learner_id=manifest.learner_id,
                    goal_id=manifest.goal_id,
                    index_type=manifest.index_type,
                    embedding_model=manifest.embedding_model,
                    embedding_dimension=manifest.embedding_dimension,
                    generation=manifest.generation,
                    vector_count=manifest.vector_count,
                    storage_key=manifest.storage_key,
                    checksum=manifest.checksum,
                    status=manifest.status.value,
                )
            )
            self._session.add(
                KnowledgeChangeSetRecord(
                    change_set_id=change_set.change_set_id,
                    learner_id=change_set.learner_id,
                    goal_id=change_set.goal_id,
                    resource_id=change_set.resource_id,
                    resource_version_id=change_set.resource_version_id,
                    payload=change_set.model_dump(mode="json"),
                    index_version=change_set.index_version,
                    processing_version=change_set.processing_version,
                )
            )
            await self._session.flush()
            await self._session.commit()
        except Exception:
            await self._session.rollback()
            raise

    async def invalidate_resource_units(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> list[str]:
        """
        Input:
            learner_id (uuid.UUID):
                Owning learner identifier.
            resource_id (uuid.UUID):
                Resource whose knowledge units should be deactivated.

        Processing:
            1. Mark matching active `KnowledgeUnitRecord` rows as `is_active = False`.
            2. Commit and return invalidated unit IDs.

        Output:
            list[str]:
                List of invalidated `knowledge_unit_id` strings.

        Edge Cases Considered:
            - Does not affect knowledge units belonging to other resources.
        """
        stmt = select(KnowledgeUnitRecord).where(
            KnowledgeUnitRecord.learner_id == learner_id,
            KnowledgeUnitRecord.resource_id == resource_id,
            KnowledgeUnitRecord.is_active.is_(True),
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        ids = [row.knowledge_unit_id for row in rows]
        for row in rows:
            row.is_active = False
        await self._session.commit()
        return ids
