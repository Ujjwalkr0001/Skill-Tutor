# HunarVerse AI — Comprehensive Interactive Tutor Intelligence & Integration Audit

**Date:** 2026-12-28<br>
**Mode:** Read-only production code audit + isolated deterministic & log-based evaluation
**Artifacts Generated:**
- `docs/evaluations/interactive-tutor-metrics.json`
- `docs/evaluations/interactive-tutor-runtime-traces.jsonl`
- `docs/graphs/graph-tutor-connectivity-audit.dot`
- `docs/graphs/graph-tutor-connectivity-audit.png` (rendered via `pillow_fallback` because `dot` CLI is not on `PATH`)
- `scripts/eval_tutor_connectivity_audit.py`

---

## Executive Summary

HunarVerse AI has strong **offline preparation** (M10 discovery, M11/11.1/11.2 ingestion, Sarvam embeddings, Neon `pgvector`, Neo4j AuraDB, atomic `SkillPrepCache`) and fast **real-time perception/voice** (Electron VAD, Gemma 4 speech-start prefetch `100%` hit rate, WinOCR + `box_snapper.py` `0.14 ms` P50, Bulbul v4 Flash WS TTS `613.2 ms` TTFA, dynamic multilingual switching `5/5`).

**Why it still behaves like a reactive voice assistant instead of a human tutor:**
1. **Zero live GraphRAG / `pgvector` / Neo4j retrieval** during `/api/v1/demo/ask-live` or `/api/v1/demo/check-action` — only a static `relevant_educational_context[:280]` slice (`31.3%` kept in fixture).
2. **Zero live M08/M09 verification calls** during `/api/v1/demo/check-action` — practical verification uses a generic vision prompt instead of `ExpectedState`/`ObservedState` mathematical verification.
3. **Zero memory/context in Freeform Q&A** (`desktop_live_call`): `lesson_ctx_block = ""` and `record_conversation_turn()` is skipped when `cp3_sess is None`.
4. **In-memory session store (`TeachingSessionManager._sessions`)** is lost on every server reload (evidenced by live `404 Not Found` on `GET /api/v1/cp3/sessions/ts_40cd1bc13b95` in `task-3078.log`).
5. **Aggressive prompt truncation:** conversation history retains `6` turns (`learner[:220]`, `tutor[:260]`) and injects only `3` turns (`learner[:60]`, `tutor[:70]`); `common_mistakes[:3]`; `source_knowledge_unit_ids[:8]`.

---

## 1. End-to-End Connectivity Matrix

| Pipeline Link | Actual Source → Destination | Schema / Data | Live Status | Persisted / Retrieved / Truncated |
| :--- | :--- | :--- | :--- | :--- |
| Goal → Discovery | `checkpoint3.html` → `POST /api/v1/cp3/prepare` → M10 | `raw_goal`, `preferred_language`, `proficiency_level` | **ACTIVE** | Cached in `SkillPrepCache` (`EXACT_HIT` P50 `16.82 ms`) |
| Discovery → Acquisition/Ingest | M10 → M11/11.1/11.2 (`yt-dlp`, FFmpeg) | `ResourceCandidate` → frames/transcripts/KUs | **ACTIVE** | Local disk cache + manifests |
| KUs → Embeddings | M05/M11.3 → `SarvamEmbeddingProvider` | 768-dim `embeddinggemma-2` vectors | **ACTIVE (Offline)** | Written to Neon `pgvector` |
| KUs → Knowledge Graph | M11.3 → Neo4j AuraDB (TLSv1.3) | Nodes & procedural relationships | **ACTIVE (Offline)** | Written on prepare; **NOT queried live** |
| Plan → Session Runtime | `POST /api/v1/cp3/lessons/start` → `compile_lesson_context()` → `SESSION_MANAGER.create_session()` | `CompiledLessonContext` (`source_knowledge_unit_ids[:8]`) | **ACTIVE (In-Memory)** | **LOST** on server restart (`_sessions` dict only) |
| Neon `pgvector` → Live Tutor | `PgVectorStore` → `/api/v1/demo/ask-live` | None | **DISCONNECTED** | Zero live retrieval calls in `m07_5_demo/router.py` |
| Neo4j AuraDB → Live Tutor | Neo4j → `/api/v1/demo/ask-live` | None | **DISCONNECTED** | Zero live graph expansion calls |
| Runtime → Guided Prompt | `build_compact_prompt_context()` → `PREFETCH_HIT+105B` | ~`1,303.7` chars (`~326` tokens avg) | **PARTIAL** | `edu_ctx[:280]` (`31.3%` kept), `history[-3:]` (`60`/`70` chars) |
| Runtime → Freeform Prompt | `desktop_live_call` → `PREFETCH_HIT+105B` | `lesson_ctx_block = ""` | **DISCONNECTED** | No history, no curriculum, no learner state |
| Fresh Gemma Fallback → Pedagogy | `SarvamGemmaVisionProvider` → `ask-live` | Free-form prompt (no `build_persistent_tutor_system_prompt`) | **PARTIAL** | Loses `INTENT`, `ACTION`, `ASSESSMENT`, `STEP` queue |
| Overlay → Grounding | `overlay.js` → `prefetch-screen` → `box_snapper.py` | `overlay_rect` + OCR word IDs (`B<n>`) | **ACTIVE** | `snap=HIT` `71.43%` (`15/21`), P50 `0.14 ms` |
| Overlay → Action Verification | `overlay.js` (`1.5s` settle) → `/api/v1/demo/check-action` | Screenshot + `previous_instruction` | **PARTIAL** | Vision diff judge; **no M08/M09 executor** |
| M08 / M09 → Live Check | `m08_verification` / `m09_generalized_verification` → `check-action` | None | **DISCONNECTED** | Zero imports in `m07_5_demo/router.py` |
| Pedagogy → Session State | `apply_pedagogical_decision()` → `TeachingSession` | `CompetencyAssessment`, `TeachingState` | **ACTIVE (In-Memory)** | Deterministic guards pass `50/50` (`100%`) |
| Tutor → TTS & Language | `_synthesize_unified_tts()` → Bulbul v4 Flash WS | `effective_lang`, `shubh_enhi_ads` | **ACTIVE** | `5/5` logged turns match `reply_lang == tts_lang` |

See visual diagram: [graph-tutor-connectivity-audit.png](../graphs/graph-tutor-connectivity-audit.png) and [graph-tutor-connectivity-audit.dot](../graphs/graph-tutor-connectivity-audit.dot).

---

## 2. Live Conversational Agent & Context Budget Audit

Measured via `TeachingSessionManager.build_compact_prompt_context()` in [lesson_runtime.py](../../backend/app/modules/m12_checkpoint3/lesson_runtime.py):

- **Injected fields (guided only):** `Skill`, `Teaching Language`, `Module`, `Lesson`, `Current Objective`, `Expected Outcome`, `Current Teaching State`, `Assessment Status`, `Remediation Already Tried`, `Completed Objectives`, `Common Mistakes[:3]`, `Educational Evidence[:280]`, `Recent Conversation[-3:]` (`learner[:60]`, `tutor[:70]`).
- **Missing fields:** live GraphRAG passages, Neo4j prerequisites, `reference_artifact_ids`, full `observable_completion_conditions`, full prior step explanations/questions, `learner_questions` list, Freeform Q&A history.
- **Token budget (`PREFETCH_HIT+105B`):**
  - Guided `max_tokens=340`; Freeform `max_tokens=240`.
  - Compact lesson context avg: **`1,303.7 chars` (`~325.9 tokens`)**.
- **Bonus schema bug discovered during audit:** `CompiledLessonContext.language_config` has `Field(default_factory=resolve_language_config)`, which raises `TypeError` if `language_config` is omitted because `resolve_language_config(teaching_language)` has no default parameter.

---

## 3. Pedagogical Intelligence Audit

| Capability | Decision Mechanism | Status |
| :--- | :--- | :--- |
| Initiate teaching without user question | Speaks Step 1 on session bind (`speakStepInstruction`) | **PARTIAL** (scripted initial step, not adaptive opener) |
| Explain concepts before practical action | Prompt instruction in `pedagogy.py` | **PARTIAL** (no dynamic concept-check gate) |
| Demonstrate & highlight UI elements | Model picks `B<n>` IDs → `box_snapper.py` | **ACTIVE** (`71.43%` hit rate) |
| Ask meaningful cross-questions | Model chooses `ASK_CROSS_QUESTION` | **PARTIAL** (no curriculum question bank or retrieval) |
| Wait for learner answer / action | Explicit `TeachingState` (`WAITING_FOR_LEARNER_*`) + `1.5s` settle | **ACTIVE** |
| Evaluate conceptual & practical correctness | Model `ASSESSMENT:` + vision check-action | **PARTIAL** (no M08/M09 math verification live) |
| Re-explain differently / avoid repeats | Tracks `strategies_tried` in `CompetencyAssessment` | **PARTIAL** (guided only; lost on restart) |
| Idle hint without progress | Hardcoded `25s` timer in `overlay.js` | **TIMER-DRIVEN** |
| Resume after spontaneous question | `non_advancing_intents` guard blocks premature advance | **ACTIVE** (`50/50` scripted) |
| Persist mastery across restarts | In-memory dict only | **MISSING** |

---

## 4. Quantitative Metrics Scorecard

### A. Live Log Performance & Reliability (`task-*.log` parsed)
| Metric | n | P50 | P95 | Min | Max |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `stt_saaras_v4` | 23 | `1,607.8 ms` | `4,483.33 ms` | `954.0 ms` | `4,979.7 ms` |
| `reasoning_prefetch_105b` | 42 | `2,540.7 ms` | `5,416.3 ms` | `1,486.7 ms` | `5,856.5 ms` |
| `prefetch_gemma4_vision` | 24 | `1,460.3 ms` | `3,977.9 ms` | `760.4 ms` | `5,595.6 ms` |
| `prefetch_winocr` | 24 | `651.0 ms` | `1,720.77 ms` | `366.5 ms` | `2,249.4 ms` |
| `warm_ocr_background` | 41 | `3,780.0 ms` | `4,856.4 ms` | `1,769.0 ms` | `5,360.4 ms` |
| `box_snapping` | 21 | `0.14 ms` | `20.66 ms` | `0.03 ms` | `31.05 ms` |
| `tts_ttfa_bulbul_v4_ws` | 41 | `613.2 ms` | `1,451.0 ms` | `462.1 ms` | `4,832.9 ms` |
| `tts_total_bulbul_v4_ws` | 41 | `1,228.7 ms` | `3,877.5 ms` | `888.6 ms` | `5,387.5 ms` |
| `end_to_end_turn` | 21 | `7,734.5 ms` | `10,178.0 ms` | `3,975.9 ms` | `11,428.9 ms` |
| `cache_exact_hit_prep` | 29 | `16.82 ms` | `81.31 ms` | `5.73 ms` | `170.15 ms` |

- **Prefetch hit rate:** `21/21` (`100.0%`)
- **OCR grounding snap HIT rate:** `15/21` (`71.43%`, avg `2.67` boxes/hit)
- **Language consistency (`reply_lang == tts_lang`, post-fix logs):** `5/5` (`100.0%`)

### B. Deterministic Scripted 5-Scenario Audit (50 turns: Excel, PowerPoint, Coding, Handwriting, French)
*(Clearly labeled `scripted_integration_test`, NOT human learner evaluation.)*
- **Lesson-context injection rate:** `1.0` (`50/50`)
- **Expected-outcome availability rate:** `1.0` (`50/50`)
- **Progression guard accuracy:** `1.0` (`50/50` — `0.0%` premature progression on confusion/questions/pause)
- **Prompt context avg size:** `1,303.7 chars` (`~325.9 tokens`)
- **Educational context kept ratio:** `0.3132` (`68.7%` truncated at `[:280]` chars)
- **Turns hitting 6-turn history cap:** `25/50` (`50.0%`)

### C. Honestly Marked `NOT_MEASURED` Metrics
- `stt_wer_cer` — requires human-annotated reference audio transcripts.
- `precision_recall_mrr_ndcg_live_rag` — live GraphRAG retrieval is not called during `ask-live`.
- `misconception_detection_f1` — requires labeled real-learner misconception dataset.
- `bbox_iou` — requires pixel ground-truth boxes across multi-app corpus.
- `pre_post_learning_effectiveness` — requires real human learner study.
- `cpu_memory_profile` — no continuous profiler attached during live Electron runs.
- `delayed_retention` — requires longitudinal human learner testing.

---

## 5. Prioritized Root Cause Analysis & Roadmap

### P0 — Broken or Disconnected Core Teaching Functionality
1. **Connect live GraphRAG (`pgvector` + Neo4j)** on-demand inside `/api/v1/demo/ask-live` (bounded top-K cosine lookup + 1-hop prerequisite expansion, cached per objective/query; zero extra Gemma calls). *Est. +40–120 ms/turn.*
2. **Persist `TeachingSession`, `CompetencyAssessment`, and `conversation_history` to Neon PostgreSQL** so server reloads and restarts do not cause `404 Not Found` and wipe mastery.
3. **Add rolling conversation memory to Freeform Q&A** (`desktop_live_call`) using the same capped ring buffer as guided lessons.
4. **Fix `CompiledLessonContext.language_config` default factory** to avoid `TypeError` when omitted.

### P1 — Contextual Continuity & Pedagogical Intelligence
1. **Increase `build_compact_prompt_context()` budget:** raise `educational_context` from `280` → `800–1200` chars (from retrieved KUs) and `conversation_history` injection from `3` → `6` turns (summarizing older turns).
2. **Unify fresh Gemma fallback** with `build_persistent_tutor_system_prompt()` / `parse_pedagogical_output()` so fresh-frame turns keep `REPLY_LANG`, `INTENT`, `ACTION`, `ASSESSMENT`, and `STEP` queues.
3. **Include `observable_completion_conditions` and `expected_post_state` in `/api/v1/demo/check-action`.**

### P2 — Adaptive Verification & Personalization
1. **Wire M08/M09 `VerificationExecutor`** into `/api/v1/demo/check-action` for camera/physical skills (handwriting/drawing/embroidery) when `selected_verification_plan != GUIDED_OBSERVATION`.
2. **Build longitudinal learner profile updates** (common mistake patterns, preferred pacing, explanation style) persisted in Neon.

### P3 — Performance & UX Optimization
1. **Reduce `end_to_end_turn` P50 (`7.73 s` → `< 3.5 s`)** by streaming `STEP 1` text to TTS immediately before full reply completes and trimming `warm_ocr_background` (`3.78 s` P50) when screen is unchanged.
2. **Install Graphviz `dot` CLI** if native layout rendering is desired (current PNG uses clean Pillow fallback).
