# ADR — Real-Time Conversation Orchestration Framework

**Date:** 2026-12-27  
**Status:** Accepted  
**Context:** Module 7.8 requires continuous full-duplex-style voice + visual tutoring on a CPU-only Windows 11 development environment with Sarvam AI (`saaras:v4`, `bulbul:v4-flash`/`v3`, `sarvam-105b-conversations`).

## Candidates Evaluated

| Criterion | Pipecat | LiveKit Agents | Custom FastAPI + asyncio + WS |
|---|---|---|---|
| **Sarvam Compatibility** | Good (community/official plugins) | Requires custom plugin wiring | Direct verified HTTP/WS control |
| **CPU & Setup Overhead** | Moderate | High (LiveKit server/media infra) | Minimal (zero extra servers) |
| **Module 7.7 Event Bridge** | Requires processor adaptation | Requires session bridge | Native direct integration |
| **Maintenance & Debuggability** | Medium | Medium-Low | High (small modular codebase) |
| **Windows CPU-Only Fit** | Good | Heavier | Best |

## Decision
Use the **existing FastAPI + asyncio + WebSocket orchestration layer** hardened with:
- Multi-dimensional `LiveSession` state
- Linguistic Hindi/Hinglish/English turn detector
- Unified `SpeechArbiter` merging learner voice & visual events
- Phrase-boundary `StreamingTextSegmenter`
- Verified Sarvam WebSocket streaming adapters with graceful REST fallback

This avoids unnecessary competing frameworks or distributed servers while preserving clean interfaces so **Pipecat** or **WebRTC** media transport can be adopted in a future deployment phase if measured scale justifies it.
