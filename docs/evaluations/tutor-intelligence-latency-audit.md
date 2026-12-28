# Critical Tutor Intelligence & Latency Audit (Post-Module 26.6.2)

**Mode:** Read-only root-cause investigation + opt-in local diagnostic instrumentation (`TUTOR_DIAG_TRACE=true`, default `false`).
**Zero teaching behaviour or architecture changes made. Modules 27–28 NOT started.**

---

## 1. Exact Root Causes & Responsible Code Locations

### A. Why `ADVANCE_LESSON` Returned `advance=False` (Stuck on `les_1_1_s1`)
- **Location:** [lesson_runtime.py](../../backend/app/modules/m12_checkpoint3/lesson_runtime.py) (lines 1170–1192).
- `non_advancing_intents` blocks `SPONTANEOUS_QUESTION`, `CLARIFICATION_REQUEST`, `CONFUSION`, `INCORRECT_ATTEMPT`, `REPEAT_REQUEST`, `PAUSE_REQUEST`.
- Even when the LLM emits `ACTION: ADVANCE_LESSON` with rationale *"Learner signaled readiness to move forward"*, live Turn 2 paired it with `INTENT: SPONTANEOUS_QUESTION` and `ASSESSMENT: NOT_ASSESSED` → `apply_pedagogical_decision()` rejected advancement and reset state to `WAITING_FOR_LEARNER_ACTION`, leaving `les_1_1_s1` permanently stuck while contradicting the tutor's spoken claim.

### B. Why `Already Explained` & `Pending Question` Fail to Prevent Repetition
- **Location:** [lesson_runtime.py](../../backend/app/modules/m12_checkpoint3/lesson_runtime.py) (lines 987–990 and 1253–1294).
- `record_conversation_turn()` chops `tutor_reply` at `[:260]` chars.
- `build_compact_prompt_context()` chops `Recent Conversation` at `[:120]` / `[:140]` chars and `Already Explained` at `[:90]` chars!
- `pending_q` is set to `"None"` whenever `current_teaching_state != WAITING_FOR_LEARNER_RESPONSE` — so `REVISIT_PREREQUISITE` (`REEXPLAINING`) and rejected `ADVANCE_LESSON` (`WAITING_FOR_LEARNER_ACTION`) **wipe the pending question**.

### C. Why Cached Curriculum Overrides Live Screen & Repeats `"Design"` Tab
- **Evidence:** Live session `ts_40f8a37b8fd7` hit cache `EXACT_HIT` (`curr_c5040d2fa1`, `prep_ms=7.38ms`) whose stored step `current_instruction` still contains `"Ribbon ... Home, Insert और Design जैसे टैब"`.
- That stale instruction and the rigid objective (`les_1_1_s1`) cause the LLM to gate spontaneous questions (like chart import) behind identifying Ribbon tabs.

### D. Opt-In Diagnostic Instrumentation Added
- Added disabled-by-default `TUTOR_DIAG_TRACE=true` hook in [router.py](../../backend/app/modules/m07_5_demo/router.py) writing sanitized JSONL rows to `data/diag_traces/<session_id>.jsonl` containing `transcript`, `det_lang`, `before/after obj & state`, `advanced`, `retrieval_status`, `provenance_ids`, full `system_prompt` / `user_prompt`, `raw_llm_output`, `parsed_decision`, `full_answer`, `annotations`, and stage timings (zero secrets logged).

---

## 2. Controlled Single-Factor Reasoning Experiments (Live `sarvam-105b-conversations`)

All variants replayed identical screen evidence (`Excel`, `Ribbon: File, Home, Insert, Page Layout, Formulas, Data, Review, View, Comments, Share, Sheet1`) and system prompt (`4,942` chars ≈ `1,235` tokens).

| Variant (Single Change) | TTFT | First Phrase | LLM Done | Intent | Action | Assessment | Behaviour Observed |
| :--- | ---: | ---: | ---: | :--- | :--- | :--- | :--- |
| **A. Current prod stale ctx** (`Design` in history) | `646.6 ms` | `916.6 ms` | `1,057.0 ms` | `SPONTANEOUS_QUESTION` | `REVISIT_PREREQUISITE` | `NOT_ASSESSED` | **Refused to answer chart question**; gated behind identifying `Insert`/`Sheet1` first (reproduces live Turn 1). |
| **B. Corrected ctx (no `Design`)** | `426.0 ms` | `665.1 ms` | `821.6 ms` | `SPONTANEOUS_QUESTION` | `REVISIT_PREREQUISITE` | `NOT_ASSESSED` | Slightly better (pointed to `B3 Insert`), still redirected to Ribbon basics. |
| **C. Explicit understanding evidence** | `387.6 ms` | `624.0 ms` | `831.6 ms` | `SPONTANEOUS_QUESTION` | `EXPLAIN_CONCEPT` | **`UNDERSTOOD_WITH_ASSISTANCE`** | Explained chart workflow **and why data selection matters**; zero Ribbon repetition. |
| **D. Revised pedagogy (answer spontaneous Q first)** | `415.1 ms` | `625.8 ms` | `812.4 ms` | `SPONTANEOUS_QUESTION` | **`DEMONSTRATE_ACTION`** | `NOT_ASSESSED` | Answered **both** `Insert` chart creation and `Data -> Get Data` import + asked clarifying cross-question. |

---

## 3. Latency Critical-Path Breakdown (Controlled vs Live Desktop `ts_40f8a37b8fd7`)

| Stage | Live Turn 1 (`v=2`) | Live Turn 2 (`v=3`) | Controlled (No Contention) | Finding |
| :--- | ---: | ---: | ---: | :--- |
| `PREFETCH` (`gemma` + `winocr`) | `2,116.8 + 1,200.3 ms` | `3,246.0 + 2,221.3 ms` | N/A | Overlaps speech end / contends on CPU/network |
| `LLM TTFT` (`sarvam-105b`) | **`7,175.6 ms` (outlier)** | `1,149.5 ms` | **`387.6–646.6 ms`** | Live Turn 1 was **11–18× slower** (provider/network spike) |
| `First validated phrase` | `7,432.3 ms` | `1,375.1 ms` | **`624.0–916.6 ms`** | Streaming parser itself adds only ~`225–270 ms` |
| `LLM ↔ TTS overlap` | `182.1 ms` | **`1,865.7 ms`** | N/A | Async producer-consumer **IS overlapping live** |
| `TTS 3× fresh Bulbul v4 WS` | `1,227 + 1,143 + 2,350 = 4,721 ms` | `2,707 + 2,140 + 2,224 = 7,071 ms` | `749 + 610 + 721 = 2,080 ms` | **3× fresh WS handshakes dominate** total turn duration (`~456–533 ms` TTFA *per clip* even in controlled test) |
| `Total stream turn` | `18,482.5 ms` | `15,196.4 ms` | `~2.9–3.1 s` (LLM+TTS) | `total` waits for ALL 3 clips; **first audible speech** is much earlier than `total` |

*(Note: Live Turn 1 & Turn 2 verbatim transcripts and `raw_llm_output` were not logged prior to adding `TUTOR_DIAG_TRACE=true`, so they are honestly omitted.)*

---

## 4. Ranked Issues (P0 / P1 / P2)

| Priority | Issue | Impact |
| :---: | :--- | :--- |
| **P0** | **`ADVANCE_LESSON` blocked by `SPONTANEOUS_QUESTION` + `NOT_ASSESSED`** | Tutor says it's moving forward while session stays stuck on `les_1_1_s1` |
| **P0** | **Spontaneous question redirected instead of answered** | Current system prompt doesn't explicitly prioritize answering spontaneous Qs before steering back |
| **P0** | **Stale cached curriculum (`curr_c5040d2fa1`) still injects `"Design"` tab** | Contradicts live Excel UI and anchors LLM to outdated text |
| **P1** | **3× fresh Bulbul v4 WS handshakes per turn (`2.1–7.1 s` total)** | Biggest controllable latency cost after `first_phrase` |
| **P1** | **`Already Explained` (`[:90]`) & `Recent Conversation` (`[:140]`) over-truncated + `pending_q` wiped** | LLM loses context of its own previous explanation & open question |
| **P1** | **System prompt bloat (`4,942` chars / `~1,235` tokens)** | Inflates TTFT variance and dilutes core pedagogical rules |
| **P2** | **Script mismatch on Roman Hinglish input** | Variants B/C/D answered in Roman script instead of Devanagari |

---

## 5. Minimal Recommended Fixes (No Architecture Rewrite)
1. **Update `pedagogy.py` system prompt** (single rule + trim duplicate wording from `~1,235` → `~750` tokens): *"Answer spontaneous questions directly FIRST using live screen elements, then briefly connect back; when learner confirms readiness to advance, emit `INTENT: NEXT_TOPIC_REQUEST` or `ASSESSMENT: UNDERSTOOD_WITH_ASSISTANCE`."*
2. **Invalidate stale pre-26.4 `data/cp3_cache/` entries** (`curr_c5040d2fa1`) so Excel curricula regenerate without `"Design"`.
3. **Widen history fields modestly** in `lesson_runtime.py`: `tutor_reply` `[:420]`, `Already Explained` `[:180]`, and preserve `pending_q` whenever the previous tutor reply ended with `?` regardless of `TeachingState`.
4. **Reuse a persistent per-turn Bulbul v4 WS connection** (or synthesize 1–2 natural grouped phrases instead of 3 micro-sentences) to cut `2×` WS handshakes per turn.
5. **Enable `TUTOR_DIAG_TRACE=true`** during the next 10-turn live session to capture exact transcripts + raw LLM outputs for final verification.

---

## 6. Proposed Scope for Modules 27–28 (Not Started)
- **Module 27 — Durable Session Persistence & Recovery:** Persist `TeachingSession` state, `conversation_history`, `competency_assessments`, and `pending_question` to Neon PostgreSQL so server restarts never return `404` or reset progress to `les_1_1_s1`.
- **Module 28 — Adaptive Mastery & Persistent Audio Transport:** Multi-turn rubric-based mastery transitions (with explicit misconception remediation loops) + persistent/reused Bulbul v4 WebSocket transport with measured P50/P95 desktop verification.
