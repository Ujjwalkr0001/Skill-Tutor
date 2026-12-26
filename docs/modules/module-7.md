# Module 07 — Cloud Vector Database Integration (`pgvector`), Personalized Curriculum Generation & Adaptive Learning Path Planning

## 1. Summary

Module 07 delivers two cohesive foundations while keeping Module 5 backward compatible:

- **Part A — Configurable Vector Store Abstraction (`backend/app/modules/m05_knowledge/indexing/`):**
  - `VectorStoreProvider` protocol with typed, provider-independent contracts (`CollectionSpec`, `VectorPayload`, `VectorRecord`, `VectorFilter`, `VectorSearchRequest`, `VectorSearchHit`, `MigrationReport`, `SyncReport`).
  - Implementations:
    - **`PgVectorStore`** (primary cloud vector DB on **Neon PostgreSQL `pgvector 0.8.7`** — zero payment card, zero extra API keys, reuses existing `POSTGRES_DSN`, full ACID parity with `knowledge_units`).
    - **`FAISSVectorStore`** (local CPU offline parity).
    - **`MockVectorStore`** (deterministic in-memory testing).
  - Strict trusted tenant filtering (`learner_id`, `goal_id`, `is_active`) and immutable ownership metadata guards.
  - Resumable, idempotent, dry-run-safe FAISS-to-provider migration (`migration_service.py`) preserving source FAISS indexes and saving rollback configuration state.
  - Incremental `KnowledgeChangeSet` synchronization and stale-ID reconciliation (`synchronization_service.py`).
  - Existing `build_and_publish_faiss_index()` and `search_faiss_index()` remain unchanged for full backward compatibility.

- **Part B — Personalized Curriculum & Adaptive Pacing (`backend/app/modules/m07_curriculum/`):**
  - Goal/competency extraction & coverage analysis from Module 6 `ProceduralGraphSnapshot`.
  - Cold-start safe `LearnerCurriculumContext` consuming `MasteryEvidenceProvider` protocol (`ColdStartMasteryProvider` returns `UNKNOWN` until Module 16 exists).
  - NetworkX topological prerequisite sequencing with priority tie-breaking and cycle fallback.
  - Source-grounded hierarchy: `Curriculum` → `LearningModule` → `Lesson` → `PracticalTask` → `PracticalStepReference` → `MasteryCheckpoint`.
  - Adaptive pacing engine (`evaluate_adaptive_pace()`) and incremental versioned revision emitting `CurriculumChangeSet`.
  - Bounded `LessonContextBundle` ready for future Module 10/15 AI teachers.
  - PostgreSQL persistence via Alembic migration `0005_m07_curriculum` and 11 REST endpoints under `/api/v1`.

## 2. Why `pgvector` Replaced Qdrant Cloud

Qdrant Cloud requires linking a credit/debit card even for its Free Cluster. Per the Module 07 fallback policy, **Neon PostgreSQL `pgvector 0.8.7`** was selected instead and verified live on both `production` and `test` branches:

- **Verification Date:** 2026-12-26
- **Official Reference:** https://neon.tech/docs/extensions/pgvector
- **Cost & Card Requirement:** Free tier included, **no payment method required**, no extra accounts or API keys.
- **Capabilities:** Exact & HNSW/IVFFlat vector search with cosine (`<=>`), inner product (`<#>`), and L2 (`<->`) operators.

## 3. Environment Configuration

```env
VECTOR_STORE_PROVIDER=pgvector
VECTOR_COLLECTION_PREFIX=hunarverse
VECTOR_DISTANCE_METRIC=cosine
VECTOR_UPSERT_BATCH_SIZE=64
VECTOR_QUERY_TIMEOUT_SECONDS=5.0
VECTOR_MAX_RETRIES=2
VECTOR_FALLBACK_ENABLED=false
```

No silent fallback occurs when `VECTOR_STORE_PROVIDER=pgvector` is missing `POSTGRES_DSN`.
