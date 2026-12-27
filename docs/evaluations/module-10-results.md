# Module 10 — Verification & Live Check Results

## 1. Automated Tests & Lint
- **Ruff Lint:** `All checks passed!`
- **Pytest:** **`23 passed in 1.54s`**:
  - `tests/unit/test_module_10.py` (`5/5` — acquisition mode strict HYBRID rule, `LearningGoal` new fields, unsafe `BLOCKED`, vague `NEEDS_CLARIFICATION`, invalid LLM JSON fallback, query/URL dedupe, SSRF blocking, flags-off protection, learner ownership isolation, equivalent wordings)
  - `tests/integration/test_module_10_discovery.py` (`2/2` — partial failure + timeout isolation + 24h TTL cache, `USER_PROVIDED` skips search, supplementary call forces `HYBRID` & respects exclusions/budget)
  - Protected regression: `test_module_09.py` (`4/4`), `test_unseen_skill_generalization.py` (`3/3`), `test_module_08.py` (`4/4`), `test_amve_physical_skills.py` (`3/3`), `test_docstrings.py` (`1/1`)

## 2. Live Provider Verification (No `mock_provider` Used)
- **Sarvam LLM (`sarvam-105b-conversations`) — LIVE VERIFIED:**
  - `embroidery` (`2,590.2 ms`): `skill='embroidery'`, `purpose='home business'`, `min=30`, `src=sarvam_llm`, `8` queries (`q0='embroidery basics for beginners in Hindi with English captions'`)
  - `conversational French` (`2,042.1 ms`): `skill='conversational French'`, `src=sarvam_llm`, `8` queries (`q0='French cultural pragmatics everyday etiquette for Hindi speakers beginner'`)
  - `origami paper folding` (`1,836.7 ms`): `skill='origami paper folding'`, `src=sarvam_llm`, `8` queries (`q0='beginner origami paper folding tutorial step by step'`)
- **Tavily Search (`TAVILY_API_KEY`) — LIVE VERIFIED:**
  - `embroidery`: `1 ok, 0 fail, 1512.7 ms` (real document/guide URLs returned)
  - `conversational French`: `1 ok, 0 fail, 1428.6 ms`
  - `origami paper folding`: `1 ok, 0 fail, 2036.7 ms`
- **YouTube Data API (`YOUTUBE_API_KEY`) — LIVE VERIFIED:**
  - `embroidery`: `1 ok, 0 fail, 897.6 ms` (real canonical `watch?v=...` URLs returned)
  - `conversational French`: `1 ok, 0 fail, 908.0 ms`
  - `origami paper folding`: `1 ok, 0 fail, 960.0 ms`
- **End-to-end live latency (3 skills, `max_queries=3`, `max_results=3`):** `2,808–3,488 ms` (`status=COMPLETED`, `accepted=6`, `rejected=0`, `0` errors).
- **Additional background Gemma calls:** `0`.
