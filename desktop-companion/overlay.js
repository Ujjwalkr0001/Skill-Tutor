/**
 * HunarVerse AI — Floating Electron Overlay Renderer (Module 7.6).
 * Talks to FastAPI low-latency endpoints + persistent WebSocket.
 */

const API_BASE = "http://127.0.0.1:8000";
const WS_BASE = "ws://127.0.0.1:8000";

const state = {
  sessionId: "desktop_companion",
  expanded: true,
  paused: false,
  muted: false,
  recording: false,
  watching: false,
  activeSourceId: null,
  inFlight: false,
  stream: null,
  timer: null,
  ws: null,
  mediaRecorder: null,
  chunks: [],
  lastAudioB64: null,
  lastSpokenKey: null,
};

const el = (id) => document.getElementById(id);

function setStatePill(s) {
  const pill = el("statePill");
  pill.textContent = s;
  pill.className = `state-pill ${s.toLowerCase()}`;
}

function sendWs(type) {
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify({ type }));
  }
}

function stopCurrentAudio() {
  const audio = el("tutorAudio");
  audio.pause();
  audio.currentTime = 0;
}

async function interruptNow() {
  stopCurrentAudio();
  sendWs("INTERRUPT");
  setStatePill("INTERRUPTED");
}

function playAudio(b64) {
  if (!b64 || state.muted) return;
  state.lastAudioB64 = b64;
  const audio = el("tutorAudio");
  stopCurrentAudio();
  audio.src = `data:audio/wav;base64,${b64}`;
  setStatePill("SPEAKING");
  audio.onended = () => setStatePill("IDLE");
  audio.play().catch(() => setStatePill("IDLE"));
}

function connectWs() {
  const ws = new WebSocket(`${WS_BASE}/ws/companion/${state.sessionId}`);
  state.ws = ws;
  ws.onmessage = (evt) => {
    const msg = JSON.parse(evt.data);
    if (msg.type === "state" && msg.data) setStatePill(msg.data.state);
    if (msg.type === "interrupted") {
      stopCurrentAudio();
      setStatePill("INTERRUPTED");
    }
  };
  ws.onclose = () => setTimeout(connectWs, 2500);
}

async function refreshSources() {
  const sources = await window.hunarverseDesktop.listCaptureSources();
  const sel = el("sourceSelect");
  sel.innerHTML = "";
  for (const src of sources) {
    const opt = document.createElement("option");
    opt.value = src.id;
    opt.textContent = src.name;
    if (src.name.toLowerCase().includes("powerpoint")) opt.selected = true;
    sel.appendChild(opt);
  }
}

async function startWatching() {
  const sourceId = el("sourceSelect").value;
  if (!sourceId) {
    el("feedbackText").textContent = "No window selected. Click Refresh and pick PowerPoint.";
    return;
  }
  if (state.timer) clearInterval(state.timer);
  state.activeSourceId = sourceId;
  state.watching = true;
  el("watchBtn").textContent = "Watching";
  el("feedbackText").textContent = "Watching selected window... analyzing now.";
  state.timer = setInterval(() => {
    if (!state.paused && state.watching) observeFrame(false);
  }, 1800);
  await observeFrame(true);
}

async function captureBlob() {
  const sourceId = state.activeSourceId || el("sourceSelect").value;
  if (!sourceId) return null;
  const jpegBytes = await window.hunarverseDesktop.captureSourceFrame(sourceId);
  if (!jpegBytes || jpegBytes.length === 0) return null;
  return new Blob([jpegBytes], { type: "image/jpeg" });
}

async function observeFrame(force = false) {
  if (state.inFlight || (!force && state.paused)) return;
  if (!state.watching && force) {
    await startWatching();
    return;
  }
  const blob = await captureBlob();
  if (!blob) {
    if (force) el("feedbackText").textContent = "Window frame empty — ensure PowerPoint is not minimized.";
    return;
  }

  state.inFlight = true;
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", "hi-IN");
    fd.append("force", String(force));
    fd.append("synthesize_audio", "true");
    fd.append("screenshot", blob, "frame.jpg");

    const resp = await fetch(`${API_BASE}/api/v1/companion/observe`, { method: "POST", body: fd });
    const data = await resp.json();
    if (data.skipped) {
      if (data.reason === "UNCHANGED_FRAME") {
        el("metricsText").textContent = `Skipped unchanged frame (${data.change_detect_ms}ms diff)`;
      }
      return;
    }

    el("stepText").textContent = data.current_step.title;
    const v = data.verification.verdict;
    const vp = el("verdictPill");
    vp.textContent = v;
    vp.className = `verdict-pill ${v === "CORRECT" ? "ok" : v === "INCORRECT" ? "bad" : "warn"}`;
    el("feedbackText").textContent = data.feedback.spoken_feedback;
    el("chipLlm").textContent = data.fast_path ? "FastPath: 0.2ms" : `LLM: ${Math.round(data.feedback.reasoning_latency_ms)}ms`;
    el("chipTts").textContent = data.tts_cache_hit ? "Bulbul: CACHE" : `Bulbul: ${data.tts_ms ?? "--"}ms`;
    el("metricsText").textContent = `OCR ${Math.round(data.ocr_ms)}ms | Total ${Math.round(data.total_ms)}ms`;
    const stateKey = `${data.current_step.step_id}:${data.observed_state.active_ui_tab}:${data.verification.verdict}`;
    if (data.audio_base64 && (force || stateKey !== state.lastSpokenKey)) {
      state.lastSpokenKey = stateKey;
      playAudio(data.audio_base64);
    }
  } catch (err) {
    el("metricsText").textContent = `Backend offline: ${err.message}`;
  } finally {
    state.inFlight = false;
  }
}

async function togglePTT() {
  const btn = el("askBtn");
  if (state.recording && state.mediaRecorder) {
    state.mediaRecorder.stop();
    state.recording = false;
    btn.classList.remove("recording");
    btn.textContent = "Ask (Mic)";
    return;
  }

  await interruptNow();
  try {
    const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.chunks = [];
    state.mediaRecorder = new MediaRecorder(mic);
    state.mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) state.chunks.push(e.data);
    };
    state.mediaRecorder.onstop = async () => {
      mic.getTracks().forEach((t) => t.stop());
      const blob = new Blob(state.chunks, { type: "audio/webm" });
      await sendVoiceQuestion(blob);
    };
    state.mediaRecorder.start();
    state.recording = true;
    btn.classList.add("recording");
    btn.textContent = "Stop";
    setStatePill("LISTENING");
  } catch {
    el("feedbackText").textContent = "Microphone access denied.";
  }
}

async function sendVoiceQuestion(blob) {
  setStatePill("THINKING");
  el("chipStt").textContent = "Saaras: ...";
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", "hi-IN");
    fd.append("audio", blob, "q.webm");
    const sttResp = await fetch(`${API_BASE}/api/v1/demo/transcribe`, { method: "POST", body: fd });
    const stt = await sttResp.json();
    el("chipStt").textContent = `Saaras: ${Math.round(stt.latency_ms)}ms`;
    if (!stt.transcript) {
      el("feedbackText").textContent = "Saaras heard silence — hold Ask (Mic) and speak clearly, then click Stop.";
      setStatePill("IDLE");
      return;
    }
    el("feedbackText").textContent = `Heard: "${stt.transcript}" — thinking with Sarvam LLM...`;

    const askResp = await fetch(`${API_BASE}/api/v1/demo/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: state.sessionId,
        question: stt.transcript,
        language: "hi-IN",
        synthesize_audio: true,
      }),
    });
    const ans = await askResp.json();
    el("feedbackText").textContent = ans.answer;
    el("chipLlm").textContent = `LLM: ${Math.round(ans.reasoning_latency_ms)}ms`;
    el("chipTts").textContent = `Bulbul: ${Math.round(ans.tts_latency_ms ?? 0)}ms`;
    if (ans.audio_base64) playAudio(ans.audio_base64);
  } catch (err) {
    el("feedbackText").textContent = `Voice error: ${err.message}`;
    setStatePill("IDLE");
  }
}

function togglePause() {
  state.paused = !state.paused;
  el("pauseBtn").textContent = state.paused ? "Resume" : "Pause";
  sendWs(state.paused ? "PAUSE" : "RESUME");
}

function toggleMute() {
  state.muted = !state.muted;
  el("muteBtn").textContent = state.muted ? "Unmute" : "Mute";
  if (state.muted) stopCurrentAudio();
  sendWs(state.muted ? "MUTE" : "UNMUTE");
}

function toggleCollapse() {
  state.expanded = !state.expanded;
  el("expandedBody").classList.toggle("hidden", !state.expanded);
  window.hunarverseDesktop.setExpanded(state.expanded);
}

window.hunarverseDesktop.onShortcutPTT(togglePTT);
window.hunarverseDesktop.onShortcutMute(toggleMute);

el("refreshSourcesBtn").addEventListener("click", refreshSources);
el("watchBtn").addEventListener("click", startWatching);
el("askBtn").addEventListener("click", togglePTT);
el("checkBtn").addEventListener("click", () => observeFrame(true));
el("pauseBtn").addEventListener("click", togglePause);
el("muteBtn").addEventListener("click", toggleMute);
el("repeatBtn").addEventListener("click", () => {
  if (state.lastAudioB64) playAudio(state.lastAudioB64);
  else el("feedbackText").textContent = "No audio recorded yet. Click Watch/Check or Ask (Mic) first.";
});
el("collapseBtn").addEventListener("click", toggleCollapse);
el("quitBtn").addEventListener("click", () => window.hunarverseDesktop.quit());

connectWs();
refreshSources();
