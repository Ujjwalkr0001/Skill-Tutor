# Module 7.5 — Working Multimodal AI Tutor MVP (Sarvam Checkpoint 2)

## 1. Objective
Minimal, genuinely working vertical slice of HunarVerse AI for the Sarvam Checkpoint 2 15-second demo:
- Observes the **actual Microsoft PowerPoint desktop window** via browser `getDisplayMedia()`.
- Automatically captures frames every **2.5 seconds** (with frame-change detection, single in-flight guard, and pause during audio playback), plus manual **Check My Step** fallback.
- Performs real local CPU OCR (`rapidocr-onnxruntime`) and detects the active ribbon tab **strictly from toolbar controls BELOW the tab bar** (Home, Transitions, Animations, Insert, Slide Show, or `UNCERTAIN`).
- Compares dynamic `ObservedState` against Module 6 `ExpectedState`.
- Generates concise native-language Hindi/English corrective feedback using **live Sarvam LLM (`sarvam-105b-conversations`)**.
- Synthesizes real audible speech using **live Sarvam Bulbul v3 TTS (`bulbul:v3`, speaker `priya`)**.
- Supports push-to-talk learner voice questions using **live Sarvam Saaras v4 STT (`saaras:v4`, `mode=codemix`)**.
- Displays real execution status & measured latency for every provider in the **Sarvam AI — Live Activity** panel.

## 2. Verified Live Sarvam Integrations
| Product | Model Identifier | Endpoint | Live Smoke Result |
|---|---|---|---|
| **Bulbul TTS** | `bulbul:v3` (`priya`, `hi-IN`) | `POST https://api.sarvam.ai/text-to-speech` | HTTP 200, **1978.8 ms**, `229,600 bytes` WAV |
| **Sarvam LLM** | `sarvam-105b-conversations` | `POST https://api.sarvam.ai/v2/chat/completions` | HTTP 200, **431.4 ms** |
| **Saaras STT** | `saaras:v4` (`mode=codemix`) | `POST https://api.sarvam.ai/speech-to-text` | Adapter live-wired; test with mic in UI |
| **Ribbon OCR** | `rapidocr-onnxruntime` (ONNX CPU) | Local in-process | No API key or cloud upload required |

## 3. Exact Windows Startup Commands
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
Open in Chrome / Edge:
```text
http://127.0.0.1:8000/demo
```

## 4. Temporary Demo Adapters
- **Lesson fixture (`lesson_fixture.py`):** Explicitly labeled `DEMO_FIXTURE` using real Module 6 `ExpectedState` and `ActionSpecification` contracts. Observation, verification, LLM feedback, and TTS audio are 100% live and dynamic.
- **Session state (`session_manager.py`):** In-memory only; screenshots are never persisted.

## 5. Checkpoint 2 Diagram
- [graph-7.5.png](../graphs/graph-7.5.png) ([DOT](../graphs/graph-7.5.dot))
