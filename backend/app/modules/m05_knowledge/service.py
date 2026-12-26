"""Module 5 knowledge processing, incremental indexing, and retrieval service."""

from __future__ import annotations

import time
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import AppSettings
from backend.app.core.exceptions import ResourceNotFoundError
from backend.app.modules.m03_resources.service import ResourceService
from backend.app.modules.m03_resources.storage.local_storage import LocalStorageProvider
from backend.app.modules.m04_ingestion.repository import IngestionRepository
from backend.app.modules.m04_ingestion.schemas import SourceArtifact
from backend.app.modules.m05_knowledge.chunking import create_knowledge_chunks
from backend.app.modules.m05_knowledge.config import KnowledgeProcessingConfig
from backend.app.modules.m05_knowledge.embeddings import DeterministicEmbeddingService
from backend.app.modules.m05_knowledge.evidence import build_multimodal_knowledge_unit
from backend.app.modules.m05_knowledge.indexing import (
    build_and_publish_faiss_index,
    search_faiss_index,
)
from backend.app.modules.m05_knowledge.quality import (
    analyze_knowledge_coverage,
    detect_exact_duplicates,
    detect_potential_contradictions,
)
from backend.app.modules.m05_knowledge.repository import KnowledgeRepository
from backend.app.modules.m05_knowledge.schemas import (
    KnowledgeChangeSet,
    KnowledgeCoverageReport,
    KnowledgeProcessingResult,
    KnowledgeSearchResult,
    MultimodalKnowledgeUnit,
)


class KnowledgeService:
    """Orchestrates chunking, linking, quality checks, FAISS indexing, and retrieval."""

    def __init__(
        self,
        session: AsyncSession,
        storage: LocalStorageProvider,
        settings: AppSettings,
        config: KnowledgeProcessingConfig | None = None,
        embedder: DeterministicEmbeddingService | None = None,
    ) -> None:
        """
        Input:
            session (AsyncSession):
                Active async database session.
            storage (LocalStorageProvider):
                Storage provider hosting FAISS index files.
            settings (AppSettings):
                Application settings.
            config (KnowledgeProcessingConfig | None):
                Optional Module 5 configuration.
            embedder (DeterministicEmbeddingService | None):
                Optional embedding service instance.

        Processing:
            1. Store repositories, storage, settings, config, and embedder.

        Output:
            None: Initializes KnowledgeService.

        Edge Cases Considered:
            - Defaults to offline deterministic embedder without downloading large weights.
        """
        self._session = session
        self._storage = storage
        self._settings = settings
        self._config = config or KnowledgeProcessingConfig()
        self._embedder = embedder or DeterministicEmbeddingService(
            model_name=self._config.embedding_model_name,
            model_version=self._config.embedding_model_version,
            dimension=self._config.embedding_dimension,
        )
        self._k_repo = KnowledgeRepository(session)
        self._ing_repo = IngestionRepository(session)
        self._res_service = ResourceService(session, storage, settings)

    async def process_resource_knowledge(
        self,
        learner_id: uuid.UUID,
        resource_id: uuid.UUID,
    ) -> KnowledgeProcessingResult:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            resource_id (uuid.UUID):
                Target ingested resource identifier.

        Processing:
            1. Verify ownership and load resource + current version.
            2. Load Module 4 `SourceArtifact`s for the current version.
            3. Build normalized, procedure-aware `KnowledgeChunk`s and
               `MultimodalKnowledgeUnit`s.
            4. Load existing active units for the goal to run incremental exact
               duplicate detection and candidate contradiction analysis.
            5. Generate L2-normalized embeddings and atomically publish a new
               FAISS `IndexFlatIP` generation isolated to `(learner_id, goal_id)`.
            6. Persist new units, `IndexManifest`, and `KnowledgeChangeSet` atomically.

        Output:
            KnowledgeProcessingResult:
                Counts, index generation, change-set ID, and stage timings.

        Edge Cases Considered:
            - Preserves existing knowledge units when adding complementary resources.
            - Raises ResourceNotFoundError when resource has no ingested artifacts yet.
        """
        t_start = time.perf_counter()
        timings: dict[str, float] = {}

        resource = await self._res_service.get_resource(learner_id, resource_id)
        if resource.current_version_id is None:
            raise ResourceNotFoundError(message="Resource has no version to process.")

        rows = await self._ing_repo.list_artifacts_for_resource(
            resource_id, resource.current_version_id
        )
        artifacts = [SourceArtifact.model_validate(r.payload) for r in rows]
        if not artifacts:
            raise ResourceNotFoundError(
                message="No ingested SourceArtifacts found for this resource. Run Module 4 first."
            )

        t_chunk = time.perf_counter()
        chunks = create_knowledge_chunks(artifacts, self._config)
        new_units = [
            build_multimodal_knowledge_unit(
                learner_id=learner_id,
                goal_id=resource.goal_id,
                chunk=chunk,
                source_artifacts=artifacts,
                processing_version=self._config.processing_version,
            )
            for chunk in chunks
        ]
        timings["chunk_and_build_ms"] = round((time.perf_counter() - t_chunk) * 1000, 2)

        existing_units = await self._k_repo.list_active_units_for_goal(
            learner_id, resource.goal_id
        )
        duplicates = detect_exact_duplicates(new_units, existing_units)

        all_units = existing_units + new_units
        t_emb = time.perf_counter()
        all_vectors = self._embedder.generate_embeddings([u.normalized_text for u in all_units])
        timings["embedding_ms"] = round((time.perf_counter() - t_emb) * 1000, 2)

        contradictions = detect_potential_contradictions(
            all_units, all_vectors, self._config.contradiction_similarity_threshold
        )

        prev_manifest = await self._k_repo.get_latest_manifest(learner_id, resource.goal_id)
        next_gen = (prev_manifest.generation + 1) if prev_manifest else 1

        t_idx = time.perf_counter()
        manifest = build_and_publish_faiss_index(
            root_dir=self._storage.root_dir,
            learner_id=learner_id,
            goal_id=resource.goal_id,
            unit_ids=[u.knowledge_unit_id for u in all_units],
            vectors=all_vectors,
            embedding_model=self._embedder.model_name,
            embedding_model_version=self._embedder.model_version,
            generation=next_gen,
        )
        timings["index_publish_ms"] = round((time.perf_counter() - t_idx) * 1000, 2)

        change_set = KnowledgeChangeSet(
            change_set_id=f"cs_{uuid.uuid4().hex[:14]}",
            learner_id=learner_id,
            goal_id=resource.goal_id,
            resource_id=resource_id,
            resource_version_id=resource.current_version_id,
            added_knowledge_unit_ids=[u.knowledge_unit_id for u in new_units],
            potential_duplicate_relationships=duplicates,
            potential_contradiction_relationships=contradictions,
            index_version=next_gen,
            processing_version=self._config.processing_version,
        )
        await self._k_repo.persist_knowledge_batch(new_units, manifest, change_set)

        timings["total_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
        return KnowledgeProcessingResult(
            learner_id=learner_id,
            goal_id=resource.goal_id,
            resource_id=resource_id,
            resource_version_id=resource.current_version_id,
            chunk_count=len(chunks),
            knowledge_unit_count=len(new_units),
            duplicate_count=len(duplicates),
            contradiction_count=len(contradictions),
            index_generation=next_gen,
            change_set_id=change_set.change_set_id,
            timings_ms=timings,
            processing_version=self._config.processing_version,
        )

    async def search_knowledge_units(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
        query: str,
        top_k: int = 5,
    ) -> list[KnowledgeSearchResult]:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Learning goal identifier scoping the search index.
            query (str):
                Natural-language query string.
            top_k (int):
                Maximum number of ranked hits to return.

        Processing:
            1. Validate learning goal ownership.
            2. Load latest published FAISS manifest for `(learner_id, goal_id)`.
            3. Embed query and execute exact inner-product search.
            4. Resolve hit IDs strictly against active PostgreSQL records.

        Output:
            list[KnowledgeSearchResult]:
                Ranked knowledge hits with similarity scores and index generation.

        Edge Cases Considered:
            - Returns empty list cleanly if no index exists yet.
            - Never exposes cross-learner or invalidated units.
        """
        await self._res_service.validate_learning_goal_access(learner_id, goal_id)
        manifest = await self._k_repo.get_latest_manifest(learner_id, goal_id)
        if manifest is None or not query.strip():
            return []

        q_vec = self._embedder.generate_embeddings([query.strip()])
        raw_hits = search_faiss_index(self._storage.root_dir, manifest, q_vec, top_k=top_k)

        results: list[KnowledgeSearchResult] = []
        for unit_id, score in raw_hits:
            unit = await self._k_repo.get_unit_by_id(learner_id, unit_id)
            if unit is not None:
                results.append(
                    KnowledgeSearchResult(
                        knowledge_unit=unit,
                        score=score,
                        index_generation=manifest.generation,
                    )
                )
        return results

    async def get_coverage_report(
        self,
        learner_id: uuid.UUID,
        goal_id: uuid.UUID,
    ) -> KnowledgeCoverageReport:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            goal_id (uuid.UUID):
                Target learning goal identifier.

        Processing:
            1. Validate goal ownership and load active units.
            2. Compute coverage summary via `analyze_knowledge_coverage()`.

        Output:
            KnowledgeCoverageReport:
                Coverage status and identified evidence gaps.

        Edge Cases Considered:
            - Returns INSUFFICIENT cleanly when zero knowledge units exist.
        """
        await self._res_service.validate_learning_goal_access(learner_id, goal_id)
        units = await self._k_repo.list_active_units_for_goal(learner_id, goal_id)
        return analyze_knowledge_coverage(goal_id, units)

    async def get_knowledge_unit(
        self,
        learner_id: uuid.UUID,
        knowledge_unit_id: str,
    ) -> MultimodalKnowledgeUnit:
        """
        Input:
            learner_id (uuid.UUID):
                Authenticated learner identifier.
            knowledge_unit_id (str):
                Target knowledge unit identifier.

        Processing:
            1. Fetch active unit owned by `learner_id`; raise 404 if absent.

        Output:
            MultimodalKnowledgeUnit:
                Authorized knowledge unit payload.

        Edge Cases Considered:
            - Prevents cross-learner access by filtering strictly on `learner_id`.
        """
        unit = await self._k_repo.get_unit_by_id(learner_id, knowledge_unit_id)
        if unit is None:
            raise ResourceNotFoundError(
                message="Knowledge unit not found.",
                details={"knowledge_unit_id": knowledge_unit_id},
            )
        return unit
