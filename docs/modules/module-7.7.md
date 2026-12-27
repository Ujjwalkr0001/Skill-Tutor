# Module 7.7 — Universal Real-Time Action Understanding, State Transition Detection & Proactive Multimodal Tutoring

## 1. Objective
Establishes a **device-independent, skill-independent, strictly causal** real-time tutoring engine with **zero dependency on Windows UI Automation or PowerPoint-specific core contracts**.

## 2. Architecture (`backend/app/modules/m07_7_realtime_tutor/`)
- `enums.py` / `schemas.py` — Universal contracts (`VisualFrame`, `RealtimeEvent`, `UniversalObservedState`, `StateTransition`, `ActionCandidate`, `ActionCompletionResult`, `DeviationState`, `TemporalVerificationResult`, `InterventionDecision`, `PreparedResponse`, `AnnotationSample`).
- `event_bus.py` — Bounded priority-aware async `RealtimeEventBus` (preempts visual frames on interruption/speech events, deduplicates event IDs).
- `perception.py` — `MediaSourceAdapter` protocol, `CapabilityRegistry` (explicitly reports unsupported vocational detectors like stitch tension), `AdaptiveFrameSampler`, `FastPerceptionLayer`.
- `temporal.py` — `StateStabilizer` (confidence-aware hysteresis, ignores out-of-order frames), `StateTransitionDetector`, `TemporalContextManager` (bounded ring buffers + version invalidation).
- `actions.py` — `ActionLifecycleManager`, `detect_action_completion()` (decouples lifecycle from correctness; stopping motion alone never implies completion), `estimate_learner_intent()`.
- `verification.py` — Skill-independent `verify_temporal_action()`, `DeviationDetector` (grace window + immediate `SAFETY_CRITICAL` bypass + **self-correction detection**).
- `intervention.py` — `InterventionMemory`, `evaluate_intervention_policy()` (treats silence as first-class, never suppresses learner questions on correction cooldowns, cancels obsolete feedback on self-correction), `InterventionScheduler` (pre-speech revalidation).
- `conversation.py` — `TurnManager` (generation-gated barge-in), `PreemptiveResponseManager` (conditional speculative audio invalidated on mismatch).
- `evaluation.py` — Strictly causal `RecordedStreamReplay` (zero future leakage) + `evaluate_interventions()`.
- `router.py` — Exposes `/api/v1/rt/capabilities`, `/api/v1/rt/evaluate-state`, and `/api/v1/rt/live-tick` (continuous hands-free call loop).

## 2.5 Hands-Free Live Call UI Redesign (Web & Electron)
- **Web (`/demo`):** Pre-call selector (Skill/Lesson, Language, Screen/Camera mode) + single **`Start Live Session`** button. Legacy `Ask Tutor`, `Watch Screen`, `Check My Step` buttons removed from primary UI; replaced by video-call controls (`Mute Mic`, `Camera`, `Stop Share`, `Pause`, `End Call`), animated AI avatar, real-time RMS waveform, Web Audio API VAD with `echoCancellation`, automatic barge-in interruption, and collapsible **Advanced Diagnostics**.
- **Electron Floating Companion (`desktop-companion/`):** Compact always-on-top live call pill/card with `Start Live Session`, live avatar/waveform, `Mute`, `Pause`, `End Call`, and `Expand/Collapse`.
- **Automatic Pipeline:** Continuous screen/camera frames → `/api/v1/rt/live-tick` → `RapidOCR` → `StateStabilizer` → `StateTransitionDetector` → `ActionLifecycleManager` → `DeviationDetector` → `evaluate_intervention_policy()` → proactive **Sarvam LLM (`sarvam-105b-conversations`)** + **Sarvam Bulbul v3 TTS (`bulbul:v3`)**.

## 3. Research & Diagram
- Research: [module-7.7-research.md](../research/module-7.7-research.md)
- Diagram: [graph-7.7.png](../graphs/graph-7.7.png) ([DOT](../graphs/graph-7.7.dot))

## 4. Known Limitations (Honest Scope)
- Mobile native capture adapters (`MOBILE_SCREEN`) remain interface-level contracts pending mobile client implementation.
- Specialized vocational detectors (e.g., embroidery stitch tension) are explicitly reported `availability=False` in `CapabilityRegistry`.
- Full-duplex Sarvam WebSocket streaming adapters (`wss://api.sarvam.ai/text-to-speech/ws` & `/speech-to-text/ws`) are documented in `module-7.7-research.md`; live REST adapters remain active and verified in Modules 7.5/7.6.
