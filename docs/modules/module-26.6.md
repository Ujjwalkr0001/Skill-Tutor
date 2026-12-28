# Module 26.6: Low-Latency Streaming Tutor

## Components Implemented
- **`backend/app/modules/m07_8_live_conversation/incremental_tutor_stream.py` (new):**
  - `IncrementalTutorStreamParser`: buffers structured headers (`REPLY_LANG`, `INTENT`, `ACTION`, `ASSESSMENT`, `RATIONALE`, `NEXT`) until validated, suppresses raw tags from speech, and emits ordered `StreamPhraseEvent`s on multilingual sentence boundaries (`.`, `!`, `?`, Hindi `।`).
  - `stream_sarvam_105b_sse()`: live SSE token streamer for `sarvam-105b-conversations` (`stream=True`) supporting instant cancellation via `aclose()`.
- **`tests/unit/test_module26_6_streaming.py` (new):** verifies split-token header suppression, Hindi danda phrase splitting, target ID parsing, and ordering.

## Live Provider Verification
- **Sarvam-105B SSE:** `status=200`, `ttft_ms=501.6 ms`, `first_phrase_ms=702.9 ms`
- **Bulbul v4 Flash WS (`shubh_enhi_ads`):** `ttfa=495.3 ms`, `total=989.5 ms`
- **`tts_started_before_llm_done`: `true`** (`first_audio_ms=1,697.5 ms`)

## Module 26.6.1 — Production Streaming Integration
- **`backend/app/modules/m07_5_demo/router.py`:**
  - Added `POST /api/v1/demo/ask-live-stream` (`StreamingResponse`, `text/event-stream`), gated by `LIVE_STREAMING_ENABLED` (default `"true"`).
  - Reuses existing STT, perception/prefetch, scoped GraphRAG retrieval, `build_compact_prompt_context()`, `IncrementalTutorStreamParser`, `stream_sarvam_105b_sse()`, `validate_grounding_box()`, `_synthesize_unified_tts()`, and `apply_pedagogical_decision()`.
  - Emits typed SSE events: `meta`, `phrase` (complete playable Bulbul v4 WS MP3 clip + grounded `annotations`), `done`, and `error` (`fallback_allowed = (emitted_count == 0)`).
  - Preserves `POST /api/v1/demo/ask-live` untouched as non-streaming fallback.
  - Added missing imports (`json`, `Any`, `Request`, `StreamingResponse`) and local `_ts()` helper with mandatory 4-section docstring.
- **`desktop-companion/overlay.js`:**
  - Updated `handleQuestion()` to consume `/api/v1/demo/ask-live-stream` via `fetch()` + `response.body.getReader()` SSE line parser.
  - Plays Phrase #1 immediately via `streamQueue` / `drainStreamQueue()`, updating caption, `lastTutorReply`, and annotations per phrase.
  - Uses sliding `15s` inactivity timeout + `45s` overall cap.
  - Falls back to `/api/v1/demo/ask-live` **only** when `needFallback && !anyPhraseDelivered` (never replays already-delivered speech).

## Rollback
Set `LIVE_STREAMING_ENABLED=false` to force immediate fallback to `POST /api/v1/demo/ask-live` without code changes.

## Module 26.6.2 — Complete Asynchronous Streaming
- **Non-blocking producer-consumer pipeline (`router.py`):** replaced inline `yield await _emit_ev(ev)` with bounded `asyncio.Queue` producer (`maxsize=3`) and consumer (`maxsize=4`). Producer continuously drains `stream_sarvam_105b_sse()` with explicit `aclose()`; consumer synthesizes ordered Bulbul v4 WS phrases and reports `llm_tts_overlap_ms` & `first_audio_byte_ms`.
- **Prefetch & fallback correctness (`router.py`):** added `_has_complete_prefetch()` rejecting OCR-only (`snapshot == ""`) and missing-luma entries; bounded in-flight prefetch wait to `2.5s`; forwarded `transcript`, `det_lang`, `det_prob`, `stt_ms`, and `fallback_reason` to fallback; added optional `precomputed_*` form fields on `POST /api/v1/demo/ask-live` to eliminate double STT.
- **Immediate cancellation (`overlay.js` + `router.py`):** added `state.activeControllers` (`Map`) keyed by `genId`, immediately aborting superseded requests inside `interruptSpeech()`; disconnect checks run in producer, consumer, and main loop; all tasks cancelled and awaited in `finally`.
- **Delivery-aware teaching state (`router.py` + `overlay.js`):** added `POST /api/v1/demo/playback-ack` (`playback_started`, `playback_completed`, `interrupted`); full `apply_pedagogical_decision()` commits **only** on clean completion, while interrupted partial delivery records learner evidence via `record_conversation_turn()` without advancing mastery.
- **Annotation continuity (`incremental_tutor_stream.py` + `overlay.js`):** added `explicit_clear_target` (`clear_annotations`), preserving grounded highlights across continuation phrases of the same objective and clearing on explicit `TARGET: NONE`, objective change, or session end.
- **Graphviz diagram:** [graph-26.6.2.dot](../graphs/graph-26.6.2.dot).
