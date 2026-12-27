# HunarVerse AI — Modules 07 to 7.11 Architecture & Decisions Summary

> Purpose: Persistent decision log capturing everything built, tested, rejected, and finalized from **Module 07 through Module 7.11**, so future modules (Module 08+) build cleanly on proven, live-verified foundations.

---

## 1. Module-by-Module Progress Summary

| Module | What Was Built | Status |
| :--- | :--- | :--- |
| **Module 07** | Replaced Qdrant (required payment card) with **`PgVectorStore`** (`pgvector 0.8.7` on existing Neon PostgreSQL — zero extra keys/card). Added personalized curriculum generation, NetworkX prerequisite sequencing, adaptive pacing, incremental revision. | **Completed (Live Verified on Neon)** |
| **Module 7.5** | Live Multimodal AI Tutor MVP (`/demo` + `/api/v1/demo/*`). Real **Sarvam Bulbul**, **Saaras v4**, **Sarvam LLM** integrations + honest latency activity tracker. | **Completed (Live Verified)** |
| **Module 7.6** | **Electron always-on-top desktop companion** (`desktop-companion/`), global shortcuts (`Ctrl+Shift+Space`/`H`/`M`), on-demand `desktopCapturer` JPEG capture (eliminated Windows WGC `-2147467259` spam). | **Completed** |
| **Module 7.7** | Universal real-time action understanding (`m07_7_realtime_tutor`), silence/dedup/self-correction policy, hands-free video-call UI redesign (single `Start Live Session` button, Web Audio VAD + barge-in). | **Completed** |
| **Module 7.8** | Native real-time conversation engine (`m07_8_live_conversation`), Hindi/Hinglish turn classification, `SpeechArbiter`, **verified Sarvam WebSocket endpoints** (`bulbul:v4-flash`, `saaras:v4`). | **Completed** |
| **Module 7.9** | Adaptive multimodal perception (`m07_9_perception`), `OCRProvider` protocol, `RapidOCR` tuning (`det_limit_side_len=480, use_cls=False`), `SessionOCRCache`, camera Sobel text-presence gate, deterministic `PerceptionRouter` & `QuestionDependencyRouter`, `AsyncPerceptionPipeline`. | **Completed** |
| **Module 7.10** | Closed-loop visual teaching & annotations (`m07_10_visual_teaching`), `VisualGroundingEngine`, `AnnotationPlanner`, `AnnotationLifecycleManager`, DPI/mirror/letterbox coordinate mapper, OpenCV `TemplateAnnotationTracker`, `ClosedLoopActionVerifier`, idempotent `AutomaticProgressionController`, **transparent click-through Electron annotation overlay** (`annotation-overlay.{html,js}`), live camera SVG renderer (`camera-annotations.js`), **`box_snapper.py` (`Windows.Media.Ocr` + multi-ID + fuzzy OCR matching)**. | **Completed (Live Verified)** |
| **Module 7.11** | On-demand low-latency screen understanding (`m07_11_screen_understanding`), **verified Sarvam Token Factory `gemma4`** (`POST /v2/chat/completions`, inline Base64 data URI), `LatestFrameStore`, `VisualObservationCache`, atomic `GemmaBudgetGuard` (zero background calls, utterance dedup, session/daily caps), `ProceduralStateMatcher` fast path. | **Completed (Live Verified)** |

---

## 2. Final Chosen Real-Time Architecture (Live Verified)

```mermaid
flowchart TD
    A["Learner Speaks (Web Audio VAD + 350ms Debounce)"] --> B["Speech-Start Prefetch (Optional)"]
    A --> C["End of Utterance: Audio WebM"]
    B --> D["Parallel: Gemma 4 Snapshot + WinOCR ID Boxes (B0..Bn)"]
    C --> E["Sarvam Saaras v4 STT (~440-880ms)"]
    E --> F{"Fresh Prefetch Same Frame Hash?"}
    F -- Yes --> G["Sarvam 105B (row-wise ID list -> TARGET + SAY)"]
    F -- No --> H["Parallel: Gemma 4 (~505ms, 2-line HIGHLIGHT + SAY) + WinOCR (~160-325ms)"]
    G --> I["Real WinOCR Pixel Box Lookup (Zero LLM Coordinates)"]
    H --> I
    I --> J["Electron Click-Through SVG Overlay (+padding, multi-box)"]
    G --> K["Sarvam Bulbul v4 Flash WS TTS (TTFA ~500ms, speaker=shubh_enhi_ads)"]
    H --> K
    K --> L["Audio Playback (audio/mpeg, NO JSON/BOX ever spoken)"]
```

---

## 3. Live Latency Evolution (Measured on Real Sarvam APIs)

| Stage | Initial Baseline | Final Architecture | Improvement |
| :--- | :--- | :--- | :--- |
| Screen Understanding | `7,600–33,200 ms` (`RapidOCR` CPU contention) | **`340–533 ms`** (`gemma4` plain 2-line + `160–325 ms` parallel `WinOCR`) | **~15–60× faster** |
| Box Snapping | LLM guessed coords (15–25% drift) | **`0.38 ms`** (`WinOCR` exact / substring / fuzzy `>=0.72` + padding) | **Pixel-exact** |
| TTS (`Bulbul`) | `2,000–6,000 ms` (`bulbul:v3` REST, spoke raw JSON on truncation) | **`491–594 ms` TTFA / `605–787 ms` total** (`bulbul:v4-flash` WS MP3) | **~4–8× faster** |
| Background CPU Poll | `live-tick` `RapidOCR` every 4s (`7.5–13.5 s` spikes) | **Disabled** in Electron companion | **Zero contention** |
| HTTP Connections | New TLS handshake per turn | **Shared persistent `httpx.AsyncClient`** (closed on lifespan shutdown) | **Pooled keep-alive** |
| **End-to-End Turn** | **`~15,000–34,500 ms`** | **`1,778–2,709 ms`** *(best: **1.78 s**!)* | **~8–19× faster** |

---

## 4. Key Architectural Decisions (ADRs)

1. **Vector DB: `pgvector` on Neon PostgreSQL (not Qdrant)**
   - *Why:* Qdrant Cloud required a payment card even for the Free Cluster. `pgvector 0.8.7` runs inside the already-configured Neon DB with zero extra accounts, keys, or billing risk.
2. **Vision Brain: Sarvam Token Factory `gemma4` (not `RapidOCR` → `105B`)**
   - *Why:* Same `SARVAM_API_KEY`, ~`340–533 ms` latency, understands tabs/icons/floating overlays/UI relationships directly, and avoids garbled CPU OCR.
3. **Bounding Boxes: `WinOCR` / Real OCR Boxes Only (NEVER LLM Coordinates)**
   - *Why:* General VLMs (`gemma4`) drift 15–25% on small 50px UI buttons/tabs. Separating roles — **LLM decides *WHAT* (`HIGHLIGHT:`), OCR owns *WHERE* (exact padded pixels)** — eliminates coordinate drift and hallucination.
   - *Cross-platform future path:* Same box-provider contract swaps cleanly to **Android Google ML Kit** / **iOS Apple Vision** on mobile.
4. **Prompt Format: Plain 2-Line `HIGHLIGHT:` + `SAY:` (NO JSON, NO `BOX:`)**
   - *Why:* JSON responses truncated at `max_tokens=220`, causing fallback TTS to read raw JSON braces for `5.4–6.0 s`, and `BOX:` prompts caused coordinates (`213,101,311,121`) to leak into spoken audio. Plain 2-line format cut output to ~`14–17` tokens and permanently eliminated both bugs.
5. **TTS: `bulbul:v4-flash` WebSocket (`output_audio_codec="mp3"`, `speaker="shubh_enhi_ads"`)**
   - *Why:* Verified from official docs (`priya` is `bulbul:v3`-only and returns `400` on `v4-flash`). Cuts TTFA to `~500 ms` with automatic fallback to `bulbul:v3` REST only on WS failure.
6. **Electron Overlay: Transparent Click-Through + Timer Hygiene + Display Aspect Match**
   - *Why:* `transparent: true, focusable: false, alwaysOnTop: true, setIgnoreMouseEvents(true, { forward: true })`, capture matched to `primaryDisplay.bounds` aspect ratio, `clearTimeout(state.annClearTimer)` to prevent early clearing, and `+6px/+5px` padding.
7. **Fuzzy OCR Fallback (`difflib.SequenceMatcher >= 0.72`)**
   - *Why:* Handles minor OCR character confusions such as `.envexarnple` matching `.env.example` without adding dependencies or using LLM coords.

---

## 5. Known Limitations & Open Items (Before Module 08)

- **Exact SHA-256 `frame_hash` invalidates prefetch on overlay badge flicker** (`LISTENING → THINKING`), triggering fresh parallel `Gemma 4 + WinOCR` (still fast at `~1.8–2.7 s`, so acceptable — optional future win: mask overlay region before hashing).
- **Duplicate-word disambiguation:** When `hint_bbox=None`, duplicate words (e.g. `"highlight"` appearing in both UI and chat) pick the first OCR match.
- **STT Streaming:** Currently REST `saaras:v4` (`~440–880 ms`) using WebM; true streaming `wss://api.sarvam.ai/speech-to-text/ws` requires PCM/WAV (`AudioWorklet`) — optional future win.
- **Mobile & Physical Camera:** Shared schemas and SVG renderer (`camera-annotations.js`) are implemented; native Android/iOS apps and 3D world-anchored AR are not built yet.
- **Non-deterministic Sarvam API spikes:** Occasional `6–8 s` external latency spikes observed on STT/Gemma/TTS; recommend 20–30 turn p50/p95 logging before Module 08 tuning.
- **Module 08 status:** **Not started**, awaiting explicit approval after discussion.
