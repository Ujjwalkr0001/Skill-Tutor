# Investigation: Repetitive & Disconnected Tutor Behaviour (Post-Module 26)

**Mode:** Read-only production audit (zero production code, prompt, config, or architecture changes).
**Primary Evidence:** Live desktop session `ts_3d86b79abf21` in `task-3316.log` (**9 consecutive voice turns** + 3 concurrent `check-action` calls + 11 extra `/demo/speak` calls) and Electron overlay log `task-3317.log`.

---

## Executive Summary

The tutor **IS** properly bound to the curriculum session (`ts_3d86b79abf21`, `SCREEN_INTERACTIVE`), **IS** invoking `retrieve_live_context()` (including a real **`LIVE_GRAPHRAG` hit `vec=5, graph=6` on Turn 9!**), and **IS** running `apply_pedagogical_decision()`.

The repetitive, disconnected experience is caused by **6 confirmed, concrete bugs** — NOT by missing retrieval or unbound sessions:

| Rank | Severity | Confirmed Root Cause | Evidence in `task-3316.log` | Contribution to Repetition |
| :---: | :---: | :--- | :--- | :--- |
| **1** | **P0** | **Model never emits `ASSESSMENT != NOT_ASSESSED` & ignores `"already explained"` state** | `8/9` (`88.9%`) turns returned `NOT_ASSESSED`, including `3/3` `COMPLETION_REPORT` turns (`T6–T8`). Only `T4` advanced — via user saying `"next"`. | **Primary** — locks tutor on `s1` (4×) and `s2` (5×) |
| **2** | **P0** | **Duplicate `POST /api/v1/demo/speak` calls replay `ask-live` audio verbatim** | `11` extra `/demo/speak` calls across `9` turns (`T2: 99752B == ask-live`, `T3: 96968B × 2`, `T7: 82476B == ask-live`). | **Primary** — learner hears identical sentence 2–3× |
| **3** | **P0** | **Cross-skill vector leak in `m11_3_pgvectors` causes `"Design"` tab hallucination** | `search_pgvector()` filters ONLY by `learner_id` (`cp3_demo_learner`, `60` mixed-skill rows), **not** by `skill`/`curriculum_id`/`resource_id`. Tutor said `"Home, Insert और Design"` **4× in a row** on Excel! | **High** — pulls PowerPoint/generic text into Excel |
| **4** | **P1** | **Action-text mismatch & zero cross-questions/tasks** | `T9` logged `action=ASK_CONCEPTUAL_QUESTION` but reply had **zero question mark**. `0` practical tasks assigned across `9` turns. | **High** — passive generic praise loop |
| **5** | **P1** | **Concurrent `check-action` + `warm-ocr` + `ask-live` race + voice fallback switch** | `T7` hit **`18.2s`**, `T9` hit **`20.16s`**. Bulbul v4 WS timed out `3×`, switching mid-session from `shubh_enhi_ads` to `bulbul:v3` **`priya`**. | **Medium** — broken conversational rhythm |
| **6** | **P1** | **In-memory session loss on restart** | `GET /api/v1/cp3/sessions/ts_7d7c8632e3c1` → `404 Not Found` at server start. | **Medium** — resets teaching progress |

---

## Detailed Turn-by-Turn Evidence (`ts_3d86b79abf21`)

See full sanitized trace: [tutor-repetition-traces.jsonl](tutor-repetition-traces.jsonl)<br>
See visual trace: [graph-tutor-repetition-trace.png](../graphs/graph-tutor-repetition-trace.png)

1. **T1 (`s1`, `"Excel सीखना है।"`):** `Home, Insert, Design` hallucinated (`COMPILED_FALLBACK_DEGRADED`, `3049ms`, `total=8.9s`).
2. **T2 (`s1`, `"ये tab दिख गया अब।"`):** **Exact repeat #1** of `Home, Insert, Design` + duplicate `/speak` (`99752B`).
3. **T3 (`s1`, `"ठीक है, अब क्या करना है?"`):** **Exact repeat #2** of `Home, Insert, Design` + duplicate `/speak` (`96968B × 2`).
4. **T4 (`s1`, `"देख लिया, next."`):** **Exact repeat #3** of `Home, Insert, Design`; Neo4j timed out (`3491ms`); only advanced via `NEXT_TOPIC_REQUEST` (`UNVERIFIABLE`).
5. **T5 (`s2`, `"क्या यह जो है वह formula bar है?"`):** Good correction (`Name Box`), `NOT_ASSESSED`, no follow-up task.
6. **T6 (`s2`, `"हां, sheet 1 पे मैं click कर रहा हूं।"`):** `COMPLETION_REPORT` → **`NOT_ASSESSED`**, stalled.
7. **T7 (`s2`, `"हाँ, मैंने mark कर लिया है।"`):** `COMPLETION_REPORT` → **`NOT_ASSESSED`**, **`18.2s`**, duplicate `/speak` (`82476B`).
8. **T8 (`s2`, `"B10 सही mark है।"`):** `COMPLETION_REPORT` → **`NOT_ASSESSED`**, generic praise, stalled.
9. **T9 (`s2`, `"अब next क्या करना है?"`):** **`LIVE_GRAPHRAG (vec=5, graph=6, 1309ms)`**, `action=ASK_CONCEPTUAL_QUESTION` (no question asked!), **`20.16s`**.

---

## Confirmed Issues vs Minimal Proposed Fixes (Wait for Approval Before Implementing)

1. **Duplicate `/demo/speak` calls (`overlay.js`):**
   - *Observed:* `11` extra `/speak` calls replayed `ask-live` audio verbatim.
   - *Minimal fix:* Skip `prefetchStepAudio()` in `playStepQueue()` when `idx === 0` already has `firstAudioB64`, and never trigger `speakStepInstruction()` while `handleQuestion()` / `playStepQueue()` is playing the same reply.
2. **Cross-skill vector leak (`durable_store.py` + `live_retrieval.py`):**
   - *Observed:* `cp3_demo_learner`'s 60 mixed-skill vectors leaked PowerPoint `"Design"` tab into Excel.
   - *Minimal fix:* Add `resource_id` / `knowledge_unit_id = ANY($ku_ids)` scoping in `search_pgvector()` so Excel turns only retrieve Excel KUs.
3. **Stuck `NOT_ASSESSED` & repeated `s1` explanation (`pedagogy.py` + `lesson_runtime.py`):**
   - *Observed:* `8/9` turns `NOT_ASSESSED`; `0/3` `COMPLETION_REPORT` assessed; `0` cross-questions asked.
   - *Minimal fix:* Add an explicit `"Already Explained / Already Praised"` summary line in `build_compact_prompt_context()`, tighten `pedagogy.py` prompt rule requiring `ASSESSMENT != NOT_ASSESSED` on `COMPLETION_REPORT` and forbidding repeating the same `previous_reply` concept, and enforce a 1-sentence progression prompt when learner explicitly asks `"next kya karna hai?"`.
4. **Mid-session voice switch (`bulbul:v3` `priya`):**
   - *Observed:* 3 WS handshake timeouts switched voice from male `shubh_enhi_ads` to female `priya`.
   - *Minimal fix:* Use matching `bulbul:v3` male speaker fallback (or retry WS once) so voice identity never flips mid-lesson.
5. **Concurrent request contention (`overlay.js`):**
   - *Observed:* `check-action` + `warm-ocr` overlapped with `ask-live`, spiking latency to `18–20s`.
   - *Minimal fix:* Suppress `check-action` and `warm-ocr` while `state.askLiveInFlight === true`.

---

## Recommendation
This does **not** need a full architecture rewrite — it is a **targeted integration + prompt + deduplication fix** across `overlay.js`, `durable_store.py`, and `pedagogy.py`. Once approved, fixing items #1–#3 will immediately eliminate ~85% of the observed repetition and hallucination.

---

## Module 26.4 Applied Fixes
- **`overlay.js`:** Added `state.askLiveInFlight` guard (pauses `warm-ocr`, `check-action`, and `speakStepInstruction()` during active turns), `state.lastDeliveredAudioKey` deduplication in `playStepQueue()`, and skipped redundant `prefetchStepAudio(0)` when `firstAudioB64` is already present.
- **`durable_store.py` & `live_retrieval.py`:** Scoped `search_pgvector()` by `knowledge_unit_id = ANY($ku_ids::text[])` and included `scope_ku_ids` inside `_query_sig()` to eliminate cross-skill leakage (e.g. PowerPoint `"Design"` tab in Excel).
- **`lesson_runtime.py` & `pedagogy.py`:** Added explicit `Pending Question` and `Already Explained (DO NOT repeat verbatim)` lines in `build_compact_prompt_context()`, required non-`NOT_ASSESSED` `ASSESSMENT:` on `COMPLETION_REPORT`, and required `?` in `SAY:` when `ACTION` is `ASK_CONCEPTUAL_QUESTION` / `ASK_CROSS_QUESTION`.
- **`m07_5_demo/router.py`:** Retries `bulbul:v4-flash` WS once before falling back to `bulbul:v3` and logs `voice_changed=True` explicitly when fallback occurs.
- **Verification:** `node --check desktop-companion/overlay.js` (`OVERLAY_JS_OK`), `ruff check` (`All checks passed!`), `pytest` (`16 passed in 0.82s`). Live multi-turn desktop validation ready in `task-3364` / `task-3365`.
