# Module 7.6 — Desktop AI Companion & Low-Latency Interaction

## 1. Objective
Extends the working Module 7.5 MVP (without breaking `/demo` or `/api/v1/demo/*`) with:
1. **True OS-level floating Electron desktop overlay** (`desktop-companion/`):
   - Always-on-top above PowerPoint, Excel, VS Code, and browsers.
   - Draggable, collapsible (compact pill ↔ expanded card), remembers position.
   - Non-focus-stealing updates (`showInactive()`).
   - Native **`desktopCapturer`** window picker (automatically excludes the HunarVerse overlay window itself).
   - **Global shortcuts** (work while PowerPoint has focus, unregistered on exit):
     - `Ctrl + Shift + Space` — Push-to-talk voice input (also triggers immediate barge-in!)
     - `Ctrl + Shift + H` — Show / hide overlay
     - `Ctrl + Shift + M` — Mute / unmute tutor audio
2. **Low-latency backend (`backend/app/modules/m07_6_companion/`):**
   - `InteractionStateMachine` (`IDLE`, `LISTENING`, `PROCESSING`, `THINKING`, `SPEAKING`, `INTERRUPTED`, `PAUSED`, `RECOVERING`, `ENDED`) + monotonic `generation_id` barge-in invalidation.
   - `RibbonFrameChangeDetector` — downscaled grayscale ROI frame differencing skipping unchanged frames in ~5–20 ms.
   - **Fast / Slow reasoning paths** — deterministic Hindi/English templates for clear known tab mismatches (`Home`, `Transitions`, `Insert`, `Slide Show`) and verified `CORRECT` steps (~0.2 ms), routing `UNCERTAIN` / unseen / complex questions to live **Sarvam LLM (`sarvam-105b-conversations`)**.
   - `TtsAudioCache` — bounded in-memory cache of **real Sarvam Bulbul v3 WAV audio** keyed by `(language, speaker, text)` so repeated common corrections play immediately (~0.3 ms cache hit).
   - Persistent WebSocket `/ws/companion/{session_id}` + `POST /api/v1/companion/observe` + `POST /api/v1/companion/interrupt` + `GET /api/v1/companion/latency` (`p50`/`p95`).

## 2. Exact Windows Launch Commands
**Terminal 1 (Backend):**
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
**Terminal 2 (Floating Electron Overlay):**
```powershell
npm --prefix desktop-companion start
```
The existing browser UI also stays live at `http://127.0.0.1:8000/demo`.
