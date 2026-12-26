"""Async SQLAlchemy repository for persisting Module 4 extracted artifacts and runs."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.m04_ingestion.models import ExtractedSourceArtifact, IngestionRunRecord
from backend.app.modules.m04_ingestion.schemas import IngestionResult, SourceArtifact


class IngestionRepository:
    """Data-access layer for Module 4 `source_artifacts` and `ingestion_runs` tables."""

    def __init__(self, session: AsyncSession) -> None:
        """
        Input:
            session (AsyncSession):
                Active async SQLAlchemy session.

        Processing:
            1. Store session reference on the repository instance.

        Output:
            None: Initializes IngestionRepository.

        Edge Cases Considered:
            - Supports both PostgreSQL and SQLite async test sessions.
        """
        self._session = session

    async def persist_ingestion_artifacts(
        self,
        resource_version_id: uuid.UUID,
        artifacts: list[SourceArtifact],
        result: IngestionResult,
    ) -> IngestionRunRecord:
        """
        Input:
            resource_version_id (uuid.UUID):
                Resource version being persisted.
            artifacts (list[SourceArtifact]):
                Normalized SourceArtifacts produced by the pipeline.
            result (IngestionResult):
                Final pipeline summary outcome.

        Processing:
            1. Delete prior artifacts for `resource_version_id` (idempotent re-run).
            2. Insert all new `ExtractedSourceArtifact` rows.
            3. Insert an `IngestionRunRecord` capturing status, counts, and timings.
            4. Commit atomically inside a single transaction.

        Output:
            IngestionRunRecord:
                Persisted run summary row.

        Edge Cases Considered:
            - Rolls back cleanly on any database failure.
            - Does not affect artifacts belonging to other resource versions.
        """
        try:
            await self._session.execute(
                delete(ExtractedSourceArtifact).where(
                    ExtractedSourceArtifact.resource_version_id == resource_version_id
                )
            )
            for art in artifacts:
                self._session.add(
                    ExtractedSourceArtifact(
                        artifact_id=art.artifact_id,
                        resource_id=art.resource_id,
                        resource_version_id=art.resource_version_id,
                        learner_id=art.learner_id,
                        goal_id=art.goal_id,
                        artifact_type=art.artifact_type,
                        modality=art.modality.value,
                        original_text=art.original_text,
                        visual_description=art.visual_description,
                        source_locator=art.source_locator,
                        page_number=art.page_number,
                        start_timestamp_ms=art.start_timestamp_ms,
                        end_timestamp_ms=art.end_timestamp_ms,
                        extraction_method=art.extraction_method,
                        provider_name=art.provider_name,
                        confidence=art.confidence,
                        evidence_quality=art.evidence_quality.value,
                        payload=art.model_dump(mode="json"),
                        processing_version=art.processing_version,
                    )
                )

            run_record = IngestionRunRecord(
                resource_id=result.resource_id,
                resource_version_id=result.resource_version_id,
                processing_status=result.processing_status.value,
                summary_payload=result.model_dump(mode="json"),
                processing_version=result.processing_version,
            )
            self._session.add(run_record)
            await self._session.flush()
            await self._session.commit()
            await self._session.refresh(run_record)
            return run_record
        except Exception:
            await self._session.rollback()
            raise

    async def list_artifacts_for_resource(
        self,
        resource_id: uuid.UUID,
        resource_version_id: uuid.UUID | None = None,
    ) -> list[ExtractedSourceArtifact]:
        """
        Input:
            resource_id (uuid.UUID):
                Parent resource identifier.
            resource_version_id (uuid.UUID | None):
                Optional specific version filter.

        Processing:
            1. Query `source_artifacts` ordered by creation timestamp.

        Output:
            list[ExtractedSourceArtifact]:
                Matching persisted artifact records.

        Edge Cases Considered:
            - Returns empty list if ingestion has not yet produced artifacts.
        """
        stmt = select(ExtractedSourceArtifact).where(
            ExtractedSourceArtifact.resource_id == resource_id
        )
        if resource_version_id is not None:
            stmt = stmt.where(ExtractedSourceArtifact.resource_version_id == resource_version_id)
        stmt = stmt.order_by(ExtractedSourceArtifact.created_at.asc())
        return list((await self._session.execute(stmt)).scalars().all())
