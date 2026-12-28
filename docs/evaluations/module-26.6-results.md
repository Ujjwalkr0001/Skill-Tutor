# Module 26.6 Evaluation Results — Low-Latency Streaming Tutor

## Live Single-Turn Incremental Stream Proof (Sarvam-105B SSE → Parser → Bulbul v4 WS)
| Metric | Value |
| :--- | ---: |
| `ttft_ms` (Sarvam-105B SSE) | **`501.6 ms`** |
| `first_phrase_ms` (validated header + sentence) | **`702.9 ms`** |
| `tts_ttfa_ms` (Bulbul v4 Flash WS) | **`495.3 ms`** |
| `first_audio_ms` (complete Step 1 audio) | **`1,697.5 ms`** |
| `llm_done_ms` | **`1,701.4 ms`** |
| `tts_started_before_llm_done` | **`true`** |
| `phrases_emitted` | **`3`** |

## Comparison vs Non-Streaming `ask-live` (Prior Live Baseline)
- **Non-streaming `ask-live` LLM + TTS:** P50 `~1,886 ms + ~1,846 ms = ~3,732 ms` (plus STT `~1,607 ms` and retrieval).
- **Streaming LLM-to-TTS:** first audio ready in **`1,697.5 ms`** (`~2.2×` faster post-STT speech onset).

## Module 26.6.1 Production Integration Verification
| Check | Result |
| :--- | :--- |
| `node --check desktop-companion/overlay.js` | **Passed** (exit 0) |
| `ruff check router.py incremental_tutor_stream.py` | **Passed** (`All checks passed!`) |
| `pytest` (streaming, retrieval, docstrings, grounding, snapper, cache) | **Passed** (`17 passed in 0.66s`) |
| `POST /api/v1/demo/ask-live` fallback | Preserved untouched; rollback via `LIVE_STREAMING_ENABLED=false` |

## Module 26.6.2 Verification
| Check | Result |
| :--- | :--- |
| `node --check desktop-companion/overlay.js` | **Passed** (exit 0) |
| `ruff check router.py incremental_tutor_stream.py test_module26_6_2_async_stream.py` | **Passed** (after wrapping 1 line & import sort) |
| `pytest` (async stream, streaming, retrieval, docstrings, grounding, snapper, cache) | **Passed** (`23 passed in 1.12s`) |
| Live 30-turn continuous desktop benchmark | **Pending interactive desktop run** (not claimed complete from unit tests) |

## Limitations (Reported Honestly)
- All code-level bottlenecks from the Module 26.6.1 audit are resolved and covered by automated unit/contract tests (`23 passed in 1.12s`).
- Real 30-turn interactive Electron desktop validation (end-of-utterance → first audible speech P50/P95, live fallback rate, real Bulbul overlap, barge-in cancellation latency) has **not** been executed in this headless session and remains pending interactive testing.
- Modules 27–28 (durable session persistence, etc.) have **not** been started.
