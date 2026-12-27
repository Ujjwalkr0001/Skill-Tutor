# Module 7.8 — ChatGPT Voice Reference Research

**Verification Date:** 2026-12-27  
**Official References:**
- https://platform.openai.com/docs/guides/realtime
- https://help.openai.com/en/articles/8400625-voice-mode-faq
- https://docs.sarvam.ai/

## 1. Publicly Documented Capabilities vs. Observable Behavior

| Dimension | Publicly Documented / Observable | HunarVerse AI Approximation (Sarvam-First) |
|---|---|---|
| **Audio Model Architecture** | Native audio-to-audio Realtime API (proprietary) | Orchestrated streaming pipeline: `saaras:v4` STT → `sarvam-105b-conversations` LLM → `bulbul:v4-flash` / `bulbul:v3` TTS |
| **Full-Duplex Transport** | Bidirectional WebRTC / WebSocket | Persistent WebSocket control + continuous mic/video tracks (Web Audio VAD + echo cancellation) |
| **Mid-Sentence Pauses** | Semantic turn detection avoids interrupting thinking pauses | Hindi/Hinglish/English linguistic completeness classifier (`turn_detection.py`) |
| **Barge-In / Interruption** | Stops playback promptly on learner speech | Generation-gated cancellation (`interrupt_active_response()`) stops local `<audio>` & drops stale chunks |
| **Proactive Visual Speech** | Multimodal session reacts to camera/screen | Module 7.7 event bridge feeds verified visual transitions directly into the unified `SpeechArbiter` |

## 2. Engineering Distinction
HunarVerse AI does **not** claim to replicate OpenAI's proprietary native audio-to-audio foundation model. Instead, it achieves responsive, hands-free, proactive tutoring through **Sarvam streaming APIs**, **independent audio/visual state dimensions**, **unified speech arbitration**, and **context-aware silence**.
