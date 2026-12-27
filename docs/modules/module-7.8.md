# Module 7.8 — Native Real-Time Multimodal Conversation Engine

## 1. Objective
Hardens HunarVerse AI into a continuous, hands-free, full-duplex-style multimodal tutoring engine inspired by ChatGPT Voice, powered by Sarvam AI.

## 2. Research & Framework Decision
- Voice UX research: [module-7.8-voice-experience-research.md](../research/module-7.8-voice-experience-research.md)
- Framework ADR: [realtime-conversation-framework.md](../decisions/realtime-conversation-framework.md) (**FastAPI + asyncio + WebSocket** chosen over competing Pipecat/LiveKit servers for zero-overhead CPU-only Windows operation and direct Module 7.7 integration).

## 3. Core Architecture (`backend/app/modules/m07_8_live_conversation/`)
- `enums.py` / `schemas.py` — Independent state dimensions (`ConnectionState`, `LearnerAudioState`, `TutorAudioState`, `VisualObservationState`, `LearningState`) inside persistent `LiveSession` + `SharedMultimodalContext`.
- `turn_detection.py` — Hindi/Hinglish/English semantic turn detector (handles mid-sentence pauses, backchannels like `haan`/`theek hai`, explicit `ek minute`/`rukiye` interruptions, repeat/completion cues).
- `speech_arbiter.py` — Unified `SpeechArbiter` merging learner voice and Module 7.7 visual interventions (never faked as user turns) with generation-gated barge-in cancellation.
- `streaming_segmenter.py` — Buffers LLM tokens into complete Devanagari/Latin sentence boundaries (`।`, `.`, `?`, `!`).
- `sarvam_streaming.py` — Verified Sarvam WebSocket URLs (`wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash`, `wss://api.sarvam.ai/speech-to-text/ws` for `saaras:v4`) + honest runtime fallback status.
- `session_manager.py` / `router.py` — Persistent `/ws/live/{session_id}`, `/api/v1/live/status`, `/api/v1/live/sessions/start`, `/interrupt`, `/end`.

## 4. Diagram
- [graph-7.8.png](../graphs/graph-7.8.png) ([DOT](../graphs/graph-7.8.dot))

## 5. Honest Limitations
- Full-duplex Sarvam WebSocket streaming is architecturally prepared & verified from `docs.sarvam.ai`; the active browser/Electron live call currently uses continuous Web Audio VAD + low-latency REST synthesis fallback.
- Native mobile screen sharing remains a future client integration.
- Headphones are recommended during speaker-based barge-in testing.
