# Module 26: Live Knowledge Retrieval & Context Integration

## Objective
Resolve the P0 offline-online knowledge disconnect identified in `docs/evaluations/interactive-tutor-audit.md` without modifying session persistence, redesigning pedagogical reasoning, or integrating M08/M09 verification.

## Key Components Added / Updated
- **`backend/app/modules/m12_checkpoint3/live_retrieval.py` (new):**
  - Event-driven `retrieve_live_context()` with `(session_id, objective_id, query_sig)` caching.
  - Parallel `asyncio.gather` vector retrieval (injectable/reusing `PgVectorStore`) and selective Neo4j 1-hop graph expansion (`should_expand_graph()`), bounded by `2.5s` timeouts.
  - Sentence-safe, relevance-ranked, token-budgeted `assemble_budgeted_context()` (`420` tokens default, zero mid-sentence `[:280]` slicing) preserving essential lines and source provenance IDs.
  - Explicit grounding statuses: `LIVE_GRAPHRAG`, `LIVE_VECTOR_ONLY`, `CACHED_OBJECTIVE_HIT`, `COMPILED_FALLBACK_DEGRADED`, `FREEFORM_LOCAL`.
- **`backend/app/modules/m12_checkpoint3/lesson_runtime.py`:**
  - Fixed `CompiledLessonContext.language_config` default factory bug (`lambda: resolve_language_config("en-IN")`).
  - Updated `build_compact_prompt_context()` to accept `retrieved_bundle`, remove `[:280]` slicing, include `Observable Completion Conditions`, `Grounding Status`, provenance IDs, and raise history window to 4 turns (`120`/`140` chars).
- **`backend/app/modules/m07_5_demo/router.py`:**
  - `/api/v1/demo/ask-live` calls `retrieve_live_context()` once and shares `shared_lesson_ctx` across **both** `PREFETCH_HIT+105B` and fresh Gemma+WinOCR branches.
  - `/api/v1/demo/check-action` consumes objective-cached context (`allow_remote=False`, zero DB calls per screen frame) plus `expected_post_state` and `observable_completion_conditions`.
- **`tests/unit/test_module26_live_retrieval.py` (new):** Regression & deterministic retrieval evaluation suite across Excel, PowerPoint, and Coding.

## Explicitly Out of Scope (Deferred to Upcoming Modules)
- Neon PostgreSQL persistence for `TeachingSession` / `CompetencyAssessment`.
- Redesigning pedagogical turn planning.
- Live M08/M09 mathematical verification integration inside `/api/v1/demo/check-action`.
