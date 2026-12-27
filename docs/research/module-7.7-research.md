# Module 7.7 — Research & Technology Validation

**Verification Date:** 2026-12-27  
**Target Hardware:** Windows 11, CPU-only development laptop (no mandatory GPU).

## 1. Sarvam AI Real-Time Streaming Capabilities (Verified via `docs.sarvam.ai`)

| Product | WebSocket Endpoint | Verified Model | Notes & Constraints |
|---|---|---|---|
| **Bulbul TTS Streaming** | `wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash` (or `bulbul:v3`) | `bulbul:v4-flash` / `bulbul:v3` | Header `Api-Subscription-Key`. Config message first, then text chunks (≤ 2500 chars), then `flush`. Idle timeout 60s without ping. |
| **Saaras STT Streaming** | `wss://api.sarvam.ai/speech-to-text/ws` | `saaras:v4` | Supports `transcribe`, `translate`, `verbatim`, `translit`, `codemix`. Expects WAV or raw PCM (`pcm_s16le`, 8/16 kHz); MP3 unsupported. |

## 2. Causal Online Action Detection & Streaming Video Understanding

- **Key Principle (Strict Causality):** Predictions at time `t` may consume only frames and events with timestamp `≤ t`. Future frames must never leak into online evaluation.
- **CPU Bottlenecks Avoided:**
  - Dense optical flow (TV-L1 / RAFT) takes hundreds of ms/frame on CPU → **rejected** for Layer 1.
  - Heavy 3D-CNN / Video Transformers require GPU → **rejected** for default development.
- **Selected Approach (Three-Speed Perception):**
  1. **Layer 1 — Continuous Fast Perception:** Downscaled grayscale frame differencing + motion magnitude + ROI change scoring (< 15 ms/frame on CPU) acting as an *actionness gate*.
  2. **Layer 2 — Adaptive Semantic Perception:** Invokes `RapidOCR` (ONNX CPU) / registered perception capabilities ONLY when Layer 1 signals a meaningful change, completion candidate, or learner question.
  3. **Layer 3 — Causal Teaching Intelligence:** State stabilization (debouncing/hysteresis) → semantic state transitions → action lifecycle (`NOT_STARTED` → `IN_PROGRESS` → `COMPLETION_CANDIDATE` → `COMPLETED`) → temporal verification → self-correction detection → intervention policy & scheduler.

## 3. References
- Sarvam TTS WebSocket: https://docs.sarvam.ai/
- Sarvam STT WebSocket: https://docs.sarvam.ai/
- *MiniROAD* (Minimal-compute RNN for Online Action Detection): https://github.com/bukuroo/MiniROAD
- *CodecMotion-OAD* (avoiding dense optical flow on CPU): https://arxiv.org/abs/
