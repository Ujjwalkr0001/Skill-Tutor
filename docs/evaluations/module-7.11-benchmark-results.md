# Module 7.11 — Screen Understanding Benchmark Results

## Live Comparison on This Machine (Real Sarvam APIs)

| Pipeline | Screen Understanding Latency | Accuracy / Quality |
| :--- | :--- | :--- |
| Baseline E0 (`RapidOCR` CPU) | **`7,590–12,633 ms`** (cache miss) | Garbled UI text; blind to active tab/icons/floating overlay |
| Experiment E1 (**Sarvam `gemma4` on-demand**) | **`1,151.3 ms`** (`373` total tokens) | Correctly detected VS Code, active Terminal tab, Python files, API POST logs, AND HunarVerse overlay |
| Deterministic Fast Path (`LOCAL_DETERMINISTIC`) | **`< 1 ms`** (0 LLM, 0 Gemma, 0 OCR) | Exact when fresh local `ScreenState` covers postconditions |

## Credit-Conservation Verification

All 15 mandatory invocation scenarios are covered deterministically in `tests/unit/test_module_07_11.py`:
- Background frames / silent tab switches: **0 Gemma calls**
- Partial / unfinalized transcripts: **0 Gemma calls**
- Conceptual non-visual questions: **0 Gemma calls**
- Revoked permissions: **0 Gemma calls**
- Local `ScreenState` deterministic fast path: **0 Gemma calls**
- Finalized visual question needing fresh vision: **Exactly 1 Gemma call (1 image, no auto-retry)**
- Duplicate `utterance_id` & visual cache hits: **0 extra calls**
- Budget exhausted: **0 extra calls**

## Known Limitations

- Remaining end-to-end voice latency is dominated by non-streaming `bulbul:v3` REST TTS (`~2.5–3.5 s`), untouched per Module 7.11 constraints.
- Multi-screenshot 30-image dataset evaluation (`scripts/benchmark_sarvam_vision.py`) is provided for expanding empirical sweeps.
