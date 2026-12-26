# Module 5 — Multimodal Knowledge Processing, Evidence Linking and Intelligent Indexing

## 1. Module Objective

Module 5 converts Module 4's `SourceArtifact` outputs into structured, linked, searchable `MultimodalKnowledgeUnit` records indexed in isolated **FAISS CPU (`IndexFlatIP`)** vector stores, while persisting durable `KnowledgeChangeSet` events for Modules 6 and 7.

## 2. Components

- `normalization/` — Unicode NFC + whitespace normalization preserving negations, formulas, code, shortcuts, and units.
- `chunking/` — Procedure-aware & semantic boundary chunking with parent-child and `previous`/`next` linkage + factual context enrichment.
- `evidence/` — `build_multimodal_knowledge_unit()`, `classify_instructional_roles()`, `build_verification_evidence_metadata()`.
- `quality/` — Exact SHA-256 duplicate detection, candidate contradiction detection (negation polarity & numeric conflicts), and preliminary `KnowledgeCoverageReport`.
- `embeddings/` — `normalize_embeddings()` (2D/NaN/inf/zero-norm validated) and `DeterministicEmbeddingService` (cache-backed offline baseline).
- `indexing/` — Atomic **FAISS CPU `IndexFlatIP`** publication via temp files + `os.replace()`, SHA-256 checksum validation, and per-`(learner_id, goal_id)` isolation.
- `repository.py` / `service.py` / `router.py` — End-to-end incremental pipeline, semantic search, coverage report, and unit lookup APIs.

## 3. Database Schema (Alembic `0004_m05_knowledge`)

- `knowledge_units` (FKs → `learners`, `learning_goals`, `resources`, `resource_versions` CASCADE)
- `knowledge_change_sets` (durable outbox of incremental changes)
- `index_manifests` (published FAISS generation metadata and checksums)

## 4. API Endpoints

- `POST /api/v1/resources/{resource_id}/knowledge/process`
- `GET /api/v1/learners/me/goals/{goal_id}/knowledge/search?q=...&top_k=5`
- `GET /api/v1/learners/me/goals/{goal_id}/knowledge/coverage`
- `GET /api/v1/knowledge/{knowledge_unit_id}`

## 5. Actual Verification Results (2026-12-26)

- `alembic upgrade head` (live Neon PostgreSQL `production` branch): **Succeeded** (`0004_m05_knowledge`)
- `pytest tests/unit/test_module_01.py ... test_module_05.py tests/contracts/test_docstrings.py -v` → **42 passed in 11.48s**
- `pytest tests/integration/test_module_05_indexing.py -v` (live Neon PostgreSQL `test` branch + FAISS) → **1 passed in 18.13s**
- Workflow diagram: [graph-5.png](../graphs/graph-5.png) ([graph-5.dot](../graphs/graph-5.dot))

## 6. Known Limitations

- Default embedding service is `DeterministicEmbeddingService` (token-hash projection) so no large neural model weights are downloaded at startup; swap in a verified multilingual embedding model (Sarvam `/v2/embeddings` or Sentence Transformers multilingual E5/BGE) for true cross-language semantic recall benchmarks.
- Module 5 does not construct the final Neo4j procedural knowledge graph (Module 6).
