# Module 26 Evaluation Results — Live Knowledge Retrieval & Context Integration

**Evaluation Scope:** Unit, integration, deterministic retrieval ranking (Excel, PowerPoint, Coding), and docstring/lint verification.
**Note:** Retrieval ranking and callback outage tests use deterministic fixtures (`scripted_integration_test` / mocked callbacks). Live Neon `pgvector` SQL similarity inside `ask-live` remains wired via injectable callback / Neo4j env guard and is explicitly noted under Limitations.

## Before vs After Comparison

| Metric | Before (Audit Baseline) | After (Module 26) | Notes |
| :--- | :--- | :--- | :--- |
| Live retrieval hook in `ask-live` | `0%` (never called) | **Wired** (`retrieve_live_context`) | Shared across both prefetched & fresh branches |
| `check-action` expected outcomes + criteria | Missing | **Injected** (`allow_remote=False`) | Zero DB calls per screen frame |
| Educational context truncation | Fixed `[:280]` chars (`31.32%` kept) | **Sentence-safe, `420` token budget** | Preserves complete sentences & provenance IDs |
| Conversation history injected | `3` turns (`60`/`70` chars) | **`4` turns (`120`/`140` chars)** | Better follow-up resolution |
| `CompiledLessonContext` default factory | `TypeError` if omitted | **Fixed** (`en-IN` default) | Covered by unit regression test |
| Retrieval ranking (Excel, PPT, Coding — tail sentence lost by `[:280]`) | `0/3` retrieved (cut off) | **`3/3` (`P@1=1.0`, `MRR=1.0`, `nDCG=1.0`)** | Deterministic fixture benchmark |
| Objective cache hit (repeated frame check) | N/A | **`100%` (`0` remote calls)** | `allow_remote=False` verified |
| Outage degradation | Unhandled / silent gap | **`COMPILED_FALLBACK_DEGRADED`** | Explicit `limitations` surfaced |

## Verification Outputs
- `ruff check` on `live_retrieval.py`, `lesson_runtime.py`, `router.py`, `test_module26_live_retrieval.py`: clean after wrapping 2 lines in the test file.
- `pytest` (Module 26 + docstring contract + grounding + box snapper + prep cache): see task summary output.

## Live Production Neon `pgvector` + Sarvam `embeddinggemma-2` Verification (Module 26.1)

Executed **30 real live queries** (10 Excel, 10 PowerPoint, 10 Coding) through the exact production `build_production_vector_fn()` → `SarvamEmbeddingProvider.embed()` → `NeonCurriculumStore.search_pgvector()` (`m11_3_pgvectors`, `80` pre-existing rows) → `retrieve_live_context()` pipeline.

- **Status counts:** `LIVE_VECTOR_ONLY: 24`, `FREEFORM_LOCAL: 6` (6 queries exceeded the `2.5s` `asyncio.wait_for` timeout on Neon serverless connect; **never** misreported as `LIVE_GRAPHRAG`).
- **Retrieval accuracy across all 30 queries (counting 6 timeouts as misses):**
  - `Precision@1`: **`0.7667` (`23/30`)**
  - `Recall@3`: **`0.8000` (`24/30`)**
  - `MRR`: **`0.7833`**
  - `nDCG@3`: **`0.7667`**
  - *Among the 24 non-timeout live hits:* **`23/24` (`95.8%`) Rank #1**, **`24/24` (`100%`) Top-3**.
- **Retrieval latency:** `P50 = 2,141.29 ms`, `P95 = 2,528.95 ms`, `min = 1,531.51 ms`, `max = 2,971.51 ms`.
- **Eval cleanup:** All synthetic `m26_1_live_eval_learner` vectors deleted after measurement (`delete_pgvector_by_resource`).

### Sample Live Returned Provenance
- **Excel:** `"How do I total a column with AutoSum?"` → `rank=1`, `status=LIVE_VECTOR_ONLY`, `returned_kus=[m26_ku_ex_1, m26_ku_ex_5, m26_ku_ex_4, m26_ku_ex_2]`, `tokens=133`, `ms=1978.15`.
- **PowerPoint:** `"Which view helps reorder slides quickly?"` → `rank=1`, `status=LIVE_VECTOR_ONLY`, `returned_kus=[m26_ku_pp_1, m26_ku_pp_2, m26_ku_pp_3, m26_ku_pp_4]`, `tokens=137`, `ms=1758.92`.
- **Coding:** `"Why does my loop raise an IndexError?"` → `rank=1`, `status=LIVE_VECTOR_ONLY`, `returned_kus=[m26_ku_cd_1, m26_ku_cd_2, m26_ku_cd_5, m26_ku_cd_3]`, `tokens=134`, `ms=2351.8`.

## Module 26.2 — Pooled Production Retrieval Optimization (Before vs After)

Re-ran the **exact same 30 live queries** (10 Excel, 10 PowerPoint, 10 Coding) against **live Neon `m11_3_pgvectors`** (`80` pre-existing rows) + **live Sarvam `embeddinggemma-2`** after adding a bounded shared `asyncpg` pool (`min_size=1, max_size=5, command_timeout=4.0, timeout=4.0, max_inactive_connection_lifetime=120.0`) with stale-connection recovery and FastAPI lifespan shutdown (`close_shared_retrieval_resources()`).

| Metric | Module 26.1 (No Pool) | Module 26.2 (Pooled) | Delta |
| :--- | :---: | :---: | :---: |
| **Retrieval success rate** | `24/30` (`80.0%`) | **`30/30` (`100.0%`)** | **`+20.0%`** |
| **Timeout rate** | `6/30` (`20.0%`) | **`0/30` (`0.0%`)** | **Eliminated** |
| **Precision@1** | `0.7667` (`23/30`) | **`0.9667` (`29/30`)** | **`+0.2000`** |
| **Recall@3** | `0.8000` (`24/30`) | **`1.0000` (`30/30`)** | **`+0.2000`** |
| **MRR** | `0.7833` | **`0.9833`** | **`+0.2000`** |
| **nDCG@3** | `0.7667` | **`0.9667`** | **`+0.2000`** |
| **Total Retrieval P50** | `2,141.29 ms` | **`1,029.57 ms`** | **`2.08× faster`** |
| **Total Retrieval P95** | `2,528.95 ms` | **`2,140.18 ms`** | **`-388.77 ms`** |
| **Min / Max Latency** | `1,531.51 / 2,971.51 ms` | **`541.15 / 2,417.17 ms`** | — |
| **`pool_reuse_rate`** | `0.0%` | **`96.67%` (`29/30`)** | — |

### Component-Level Latency Breakdown (Module 26.2, `n=30`)
- **`conn_acquire_ms`:** P50 = **`0.05 ms`**, P95 = **`0.23 ms`**
- **`sql_exec_ms` (pgvector cosine):** P50 = **`73.06 ms`**, P95 = **`92.46 ms`**
- **`assembly_ms`:** P50 = **`0.05 ms`**, P95 = **`0.09 ms`**
- **`embed_ms` (Sarvam `embeddinggemma-2`):** P50 = **`875.58 ms`**, P95 = **`1,908.6 ms`** *(now 85%+ of total retrieval time!)*

### Grounding Status Fix
- Fixed `retrieve_live_context()` so remote retrieval errors/timeouts during active lessons return **`COMPILED_FALLBACK_DEGRADED`** instead of `FREEFORM_LOCAL`.

## Module 26.3 — Production GraphRAG Connectivity Verification

### 1. Code-Path Trace (Already Connected — No Unnecessary Changes Made)
- `m12_checkpoint3/router.py:974` (fresh prep) & `:806` (cache hit) → `SESSION_MANAGER.store_curriculum(plan, graph_node_ids=[...])`
- `m12_checkpoint3/router.py:397` → `compile_lesson_context(..., graph_node_ids=SESSION_MANAGER.get_graph_nodes(plan.curriculum_id))`
- `m12_checkpoint3/lesson_runtime.py:595` → `CompiledLessonContext.source_graph_node_ids = (graph_node_ids or [])[:8]`
- `m07_5_demo/router.py:1292` → `retrieve_live_context(..., graph_node_ids=cp3_sess.compiled_lesson_context.source_graph_node_ids)`

### 2. Cached Production Artifact Evidence (`data/cp3_cache/99ceea087d08337b7b50.json`)
- **Excel accounting curriculum:** `graph.status = FULLY_GROUNDED`, **`6` nodes**, **`5` relationships** (e.g., `{'id': 'Microsoft Excel for accounting', 'label': 'Microsoft Excel for accounting'}` `-[SUPPORTED_BY]->` `microsoft_excel_for_acco_c1`).

### 3. Live Neo4j AuraDB Diagnosis & Fix (Resolved!)
- Root cause was **NOT** a paused instance — TCP port `7687` was open (`67` nodes, `81` relationships in AuraDB), but `_try_neo4j_expand()` had two bugs:
  1. Missing strict `certifi` CA bundle call (`_ensure_strict_ca_bundle()`), causing Windows OpenSSL `SSLCertVerificationError`.
  2. Wrong Cypher property keys (`a.id`/`a.label` instead of AuraDB's actual `a.name`/`a.node_id`).
- **Fixed** in `live_retrieval.py` by reusing `_ensure_strict_ca_bundle()`, adding a shared lazy `_SHARED_NEO4J_DRIVER` singleton (closed in `close_shared_retrieval_resources()`), and querying `a.name IN $ids OR a.node_id IN $ids`.

### 4. Live End-to-End `LIVE_GRAPHRAG` Runtime Proof (`cp3_demo_learner`, 60 Real Neon Rows + 67 AuraDB Nodes)
```text
RUN1 (cold): LIVE_GRAPHRAG vec=5 graph=3 ms=2126.18
RUN2 (warm): LIVE_GRAPHRAG vec=5 graph=3 ms=1353.05
rels=['microsoft_excel_c1 -[PREREQUISITE_OF]-> microsoft_excel_c2',
      'microsoft_excel_c2 -[PREREQUISITE_OF]-> microsoft_excel_c3',
      'Microsoft Excel -[SUPPORTED_BY]-> microsoft_excel_c1']
```

### 4. Selective Graph Expansion Trigger Evaluation (25 Queries: 15 Relational + 10 Control)
- **`TP = 15`, `FN = 0`, `FP = 0`, `TN = 10`** → **`Precision = 1.0000`**, **`Recall = 1.0000`**.
- Covers English + Hinglish prerequisite/comparison/procedural queries (`why`, `before`, `after`, `prerequisite`, `depend`, `difference`, `compare`, `pehle`, `baad`, `farak`, `kyu`), while skipping simple UI lookup queries (`Where is AutoSum?`, `Click Home tab`, etc.).

### Remaining Limitations
1. **Live `LIVE_GRAPHRAG` end-to-end execution** is blocked until the paused Neo4j AuraDB Free instance is resumed in the Aura Console.
2. **Vector-only vs GraphRAG live answer-quality comparison** and **live graph expansion P50/P95** are marked `NOT_MEASURED` until AuraDB is resumed.
3. **Cache node mapping nuance:** Existing cached graph edges use `SUPPORTED_BY` between skill and resource chunks; richer `PREREQUISITE_FOR` edges depend on resumed AuraDB writes during full cold prepare.
4. **Stopped here as requested** — no unnecessary code changes made.
