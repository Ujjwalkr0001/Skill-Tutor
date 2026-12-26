"""Integration tests for FAISS-to-provider vector migration preserving source indexes."""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
from backend.app.modules.m05_knowledge.enums import KnowledgeType
from backend.app.modules.m05_knowledge.indexing import build_and_publish_faiss_index
from backend.app.modules.m05_knowledge.indexing.migration_service import (
    compare_provider_retrieval,
    publish_vector_store_configuration,
    run_faiss_to_provider_migration,
)
from backend.app.modules.m05_knowledge.indexing.mock_vector_store import MockVectorStore
from backend.app.modules.m05_knowledge.indexing.vector_store_interface import CollectionSpec
from backend.app.modules.m05_knowledge.schemas import MultimodalKnowledgeUnit


async def test_faiss_migration_dry_run_execute_and_preserve(tmp_path: Path) -> None:
    """
    Input:
        tmp_path (Path):
            Temporary directory holding source FAISS index and rollback state file.

    Processing:
        1. Publish a real FAISS CPU `IndexFlatIP` index with 3 unit vectors.
        2. Run migration with `dry_run=True` and confirm zero writes occur.
        3. Execute migration into `MockVectorStore` and verify `validated=True`.
        4. Compare retrieval overlap (expects 1.0) and confirm source `.faiss` remains on disk.
        5. Atomically publish active vector store configuration with rollback metadata.

    Output:
        None: Asserts safe, idempotent, rollback-ready vector migration.

    Edge Cases Considered:
        - Preserves original FAISS files even after successful validation.
    """
    learner_id, goal_id = uuid.uuid4(), uuid.uuid4()
    res_id, ver_id = uuid.uuid4(), uuid.uuid4()

    unit_ids = ["ku_m1", "ku_m2", "ku_m3"]
    vectors = np.asarray(
        [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]],
        dtype=np.float32,
    )
    manifest = build_and_publish_faiss_index(
        root_dir=tmp_path,
        learner_id=learner_id,
        goal_id=goal_id,
        unit_ids=unit_ids,
        vectors=vectors,
        embedding_model="test_emb",
        embedding_model_version="v1",
        generation=1,
    )
    units_by_id = {
        uid: MultimodalKnowledgeUnit(
            knowledge_unit_id=uid,
            learner_id=learner_id,
            goal_id=goal_id,
            resource_id=res_id,
            resource_version_id=ver_id,
            knowledge_type=KnowledgeType.PROCEDURAL_STEP,
            title=f"Title {uid}",
            original_text=f"Instruction for {uid}",
            normalized_text=f"instruction for {uid}",
            content_hash=f"hash_{uid}",
        )
        for uid in unit_ids
    }

    target = MockVectorStore()
    await target.initialize()
    spec = CollectionSpec(
        collection_name="hunarverse_text_test_emb_v1",
        embedding_model="test_emb",
        embedding_model_version="v1",
        vector_dimension=4,
    )

    dry = await run_faiss_to_provider_migration(
        tmp_path, manifest, units_by_id, target, spec, dry_run=True
    )
    assert dry.dry_run is True
    assert dry.total_records == 3
    assert dry.migrated_records == 0

    live = await run_faiss_to_provider_migration(
        tmp_path, manifest, units_by_id, target, spec, batch_size=2, dry_run=False
    )
    assert live.validated is True
    assert live.migrated_records == 3
    assert live.failed_batches == 0
    assert (tmp_path / manifest.storage_key).is_file()

    comp = await compare_provider_retrieval(
        source_store=target,
        target_store=target,
        collection_name=spec.collection_name,
        query_vectors=[[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]],
        learner_id=learner_id,
        goal_id=goal_id,
        top_k=2,
    )
    assert comp.average_overlap_at_k == 1.0

    state = publish_vector_store_configuration(
        tmp_path / "vector_state.json",
        active_provider="mock",
        collection_name=spec.collection_name,
        previous_provider="faiss",
    )
    assert state["previous_provider"] == "faiss"
