/**
 * HunarVerse AI — Hands-Free Floating Desktop Call Companion (Module 7.7).
 * Single button Start Live Session -> automatic on-demand desktopCapturer
 * observation + continuous Web Audio VAD + barge-in + proactive Sarvam voice.
 */

const API_BASE = window.hunarverseDesktop.apiBaseUrl;

const state = {
  sessionId: "desktop_live_call",
  languageCode: "en-IN",
  activeLesson: null,
  lastStateVersion: 0,
  expanded: true,
  active: false,
  paused: false,
  muted: false,
  highlightsHidden: false,
  endingSession: false,
  discardNextRecording: false,
  askLiveCount: 0,
  activeControllers: new Map(),
  activeStreamSeq: 0,
  lastDeliveredAudioKey: "",
  lastTutorReply: "",
  runtimeStatus: "Idle",
  obsInFlight: false,
  obsTimer: null,
  sourceId: null,
  sourceTitle: "",
  manualSourceId: null,
  sourceTimer: null,
  sourceUpdateInFlight: false,
  lastPickerTrace: null,
  micStream: null,
  audioCtx: null,
  analyser: null,
  sttSocket: null,
  sttProcessor: null,
  sttFinal: "",
  sttFinalResolve: null,
  sttEnabled: false,
  speculativeController: null,
  speculativeTimer: null,
  speculativeTranscript: "",
  vadRaf: null,
  mediaRecorder: null,
  chunks: [],
  speechStartFrame: null,
  userSpeaking: false,
  tutorSpeaking: false,
  silenceStartMs: 0,
  generationId: 0,
  annClearTimer: null,
  prefetchTimer: null,
  stepQueue: [],
  prefetchedAudio: {},
  waitAction: false,
  waitActionSig: "",
  warmInFlight: false,
  actionCheckInFlight: false,
  lastActionInstruction: "",
  queueFrameLuma: null,
  waitActionLuma: null,
  settleTimer: null,
  lastProgressAtMs: Date.now(),
  hintGivenForStep: "",
  pendingTurnId: null,
  flowTurnId: null,
};

let flowEnabled = window.HUNARVERSE_FLAGS?.TUTOR_DIAG_TRACE === true ? true : null;
let flowProbe = null;
const flowPending = [];
const sessionFlowTurnId = crypto.randomUUID();

function flowEvent(turnId, event, details = {}, speechEndWallMs = null) {
  if (flowEnabled === false) return;
  if (flowEnabled === null) {
    flowPending.push([turnId, event, details, speechEndWallMs]);
    if (!flowProbe) {
      flowProbe = fetch(`${API_BASE}/api/v1/demo/flow-enabled`)
        .then(response => response.json())
        .then(result => {
          flowEnabled = result.enabled === true;
          if (flowEnabled) for (const pending of flowPending) flowEvent(...pending);
          flowPending.length = 0;
        }).catch(() => { flowProbe = null; });
    }
    return;
  }
  const fd = new FormData();
  fd.append("session_id", state.sessionId);
  fd.append("turn_id", String(turnId || state.pendingTurnId || state.flowTurnId || sessionFlowTurnId));
  fd.append("event", event);
  const sourceFrame = new Error().stack?.split("\n")[2]?.trim() || "overlay.js:unknown";
  fd.append("source", sourceFrame);
  fd.append("details", JSON.stringify(details));
  fd.append("client_wall_ms", String(Date.now()));
  if (speechEndWallMs !== null) fd.append("speech_end_wall_ms", String(speechEndWallMs));
  fetch(`${API_BASE}/api/v1/demo/flow-event`, {method: "POST", body: fd}).catch(error => console.warn("[FLOW EVENT ERROR]", error));
}

window.addEventListener("error", event => flowEvent(state.flowTurnId, "overlay_unhandled_error", {message: event.message, stack: event.error?.stack}));
window.addEventListener("unhandledrejection", event => flowEvent(state.flowTurnId, "overlay_unhandled_rejection", {reason: String(event.reason), stack: event.reason?.stack}));

function learnerSpeechOnly(raw) {
  let text = String(raw ?? "").trim();
  if (!text) return "";
  const fenced = text.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i);
  const candidate = fenced ? fenced[1].trim() : text;
  if (/"(?:needs_screen|target_confident|target_ids|speech)"\s*:/.test(candidate) && !candidate.startsWith("{")) {
    console.warn("[SPEECH JSON FRAGMENT BLOCKED] source=overlay");
    return "";
  }
  if (candidate.startsWith("{")) {
    try {
      const parsed = JSON.parse(candidate);
      if (parsed && typeof parsed.speech === "string") {
        return parsed.speech.replace(/\s+/g, " ").trim();
      }
    } catch (err) {
      console.warn("[SPEECH JSON PARSE FAILURE] source=overlay", err?.message || err);
    }
    console.warn("[SPEECH JSON PARSE FAILURE] source=overlay");
    return "";
  }
  return candidate.replace(/\s+/g, " ").trim();
}

// Measured on real 1280x720 Excel frame (64x36 grayscale excluding overlay rect):
// unchanged: full=0.00000, max_tile=0.00000 | cursor_blink: full=0.00007, max_tile=0.00343
// 1cell_type: full=0.00018, max_tile=0.00490 | tab_switch: full=0.10663, max_tile=0.54959
const DIFF_W = 64;
const DIFF_H = 36;
const FRAME_DIFF_THRESHOLD = 0.015;
const TILE_DIFF_THRESHOLD = 0.004;

async function decodeDownscaledLuma(jpg) {
  if (!jpg || jpg.length === 0) return null;
  try {
    const bmp = await createImageBitmap(new Blob([jpg], { type: "image/jpeg" }));
    const canvas = document.createElement("canvas");
    canvas.width = DIFF_W;
    canvas.height = DIFF_H;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(bmp, 0, 0, DIFF_W, DIFF_H);
    bmp.close();
    const px = ctx.getImageData(0, 0, DIFF_W, DIFF_H).data;
    const luma = new Float32Array(DIFF_W * DIFF_H);
    for (let i = 0; i < luma.length; i++) {
      const o = i * 4;
      luma[i] = (0.299 * px[o] + 0.587 * px[o + 1] + 0.114 * px[o + 2]) / 255.0;
    }
    return luma;
  } catch {
    return null;
  }
}

function meanAbsDiffExcludingOverlay(a, b, overlayRect) {
  if (!a || !b || a.length !== b.length) return 0;
  let ox1 = -1, oy1 = -1, ox2 = -1, oy2 = -1;
  if (Array.isArray(overlayRect) && overlayRect.length === 4) {
    ox1 = Math.floor(overlayRect[0] * DIFF_W);
    oy1 = Math.floor(overlayRect[1] * DIFF_H);
    ox2 = Math.ceil(overlayRect[2] * DIFF_W);
    oy2 = Math.ceil(overlayRect[3] * DIFF_H);
  }
  let sum = 0;
  let count = 0;
  let maxTile = 0;
  // 8x6 tile grid catches 1-cell typing (0.00490) while ignoring cursor blink (0.00343)!
  for (let ty = 0; ty < DIFF_H; ty += 6) {
    for (let tx = 0; tx < DIFF_W; tx += 8) {
      let tSum = 0;
      let tCnt = 0;
      for (let y = ty; y < Math.min(DIFF_H, ty + 6); y++) {
        for (let x = tx; x < Math.min(DIFF_W, tx + 8); x++) {
          if (x >= ox1 && x <= ox2 && y >= oy1 && y <= oy2) continue;
          const d = Math.abs(a[y * DIFF_W + x] - b[y * DIFF_W + x]);
          sum += d;
          count += 1;
          tSum += d;
          tCnt += 1;
        }
      }
      if (tCnt > 0) {
        const tm = tSum / tCnt;
        if (tm > maxTile) maxTile = tm;
      }
    }
  }
  const fullMad = count > 0 ? sum / count : 0;
  return Math.max(fullMad, maxTile >= TILE_DIFF_THRESHOLD ? FRAME_DIFF_THRESHOLD : 0);
}

const el = (id) => document.getElementById(id);

/**
 * Purpose: Normalize runtime state strings to the canonical overlay status set.
 * Inputs: rawState (string) — arbitrary internal status label.
 * Outputs: Canonical label in Idle|Listening|Thinking|Speaking|Muted|Paused|Offline|Error.
 * Side Effects: None.
 */
function normalizeStatusLabel(rawState) {
  const s = String(rawState || "").trim().toUpperCase();
  if (s.includes("OFFLINE") || s.includes("RETRY")) return "Offline";
  if (s.includes("ERROR")) return "Error";
  if (s.includes("SPEAK")) return "Speaking";
  if (s.includes("THINK") || s.includes("CHECK")) return "Thinking";
  if (s.includes("PAUSE")) return "Paused";
  if (s.includes("MUTE")) return "Muted";
  if (s.includes("LISTEN") || s.includes("INTERRUPT") || s.includes("WAIT") || s.includes("LIVE")) {
    return state.muted ? "Muted" : "Listening";
  }
  return "Idle";
}

/**
 * Purpose: Synchronize disabled/active states of overlay controls with live runtime state.
 * Inputs: None (reads module-level `state`).
 * Outputs: None.
 * Side Effects: Updates DOM disabled/aria-disabled attributes and speaking highlight class.
 */
function syncControlStates() {
  const stopBtn = el("stopSpeakingBtn");
  const canStop = Boolean(state.tutorSpeaking || state.stepQueue.length > 0);
  if (stopBtn) {
    stopBtn.disabled = !canStop;
    stopBtn.setAttribute("aria-disabled", String(!canStop));
    stopBtn.classList.toggle("is-speaking", canStop);
  }
  const doneBtn = el("stepDoneBtn");
  if (doneBtn) {
    const hasLesson = Boolean(state.activeLesson);
    doneBtn.disabled = !hasLesson;
    doneBtn.setAttribute("aria-disabled", String(!hasLesson));
    doneBtn.title = hasLesson ? "Mark current step done and advance" : "Requires an active curriculum lesson";
  }
  const repeatBtn = el("stepRepeatBtn");
  if (repeatBtn) {
    const canRepeat = Boolean(state.activeLesson || state.lastTutorReply);
    repeatBtn.disabled = !canRepeat;
    repeatBtn.setAttribute("aria-disabled", String(!canRepeat));
    repeatBtn.title = canRepeat ? "Replay the last instruction or answer" : "Nothing to repeat yet";
  }
  const helpBtn = el("stepHelpBtn");
  if (helpBtn) {
    const canHelp = Boolean(state.activeLesson || state.active);
    helpBtn.disabled = !canHelp;
    helpBtn.setAttribute("aria-disabled", String(!canHelp));
  }
}

/**
 * Purpose: Keep the overlay header synchronized with active lesson or freeform conversation state.
 * Inputs: None (reads `state`).
 * Outputs: None.
 * Side Effects: Updates `#lessonStepTitle` and `#moreMetaText` text content.
 */
function updateLessonHeader() {
  const titleEl = el("lessonStepTitle");
  const moreMeta = el("moreMetaText");
  if (state.activeLesson) {
    const s = state.activeLesson;
    const titlePart = s.lesson_title || s.target_skill || "Lesson";
    if (titleEl) {
      titleEl.textContent = `Step ${s.current_step_index} of ${s.total_steps}: ${titlePart}`;
    }
    if (moreMeta) {
      moreMeta.textContent = `${s.target_skill || "Active"} • ${s.connection_stage || "CONNECTED"}`;
    }
  } else if (state.active) {
    if (titleEl) {
      titleEl.textContent = state.runtimeStatus === "Muted"
        ? "Freeform Q&A • Mic muted"
        : state.paused
          ? "Freeform Q&A • Paused"
          : "Freeform Q&A";
    }
    if (moreMeta) {
      moreMeta.textContent = "Freeform screen tutoring (no lesson bound)";
    }
  } else {
    if (titleEl) titleEl.textContent = "Ready to learn";
    if (moreMeta) moreMeta.textContent = "Voice-first mode ready";
  }
}

/**
 * Purpose: Update status badge, orb animation class, lesson header, and control availability.
 * Inputs: pillText (string), tagText (string), dotMode (string).
 * Outputs: None.
 * Side Effects: Mutates status pill, liveTag, orb CSS classes, header, and buttons.
 */
function setStatus(pillText, tagText, dotMode = "") {
  const canonical = normalizeStatusLabel(pillText);
  state.runtimeStatus = canonical;
  const resolvedMode = dotMode || canonical.toLowerCase();
  const pill = el("statusPill");
  if (pill) pill.textContent = canonical;
  const tag = el("liveTag");
  if (tag) tag.textContent = tagText || canonical.toUpperCase();
  const dot = el("avatarDot");
  if (dot) dot.className = `avatar-dot ${resolvedMode}`;
  const orb = el("voiceOrb");
  if (orb) orb.className = `voice-orb ${resolvedMode}`.trim();
  updateLessonHeader();
  syncControlStates();
}

function renderWave(level, color = "#ef1f2d") {
  const wf = el("waveform");
  if (!wf) return;
  wf.querySelectorAll("span").forEach((bar, i) => {
    const h = Math.max(4, Math.min(22, Math.round(4 + level * 20 * (0.42 + Math.abs(Math.sin(performance.now() / 110 + i * 0.7))))));
    bar.style.height = `${h}px`;
    bar.style.background = level > 0.04 ? color : "rgba(239, 68, 68, 0.35)";
  });
}

/**
 * Purpose: Immediately stop active tutor audio and invalidate any queued or in-flight steps.
 * Inputs: reason (string) — diagnostic tag describing what triggered interruption.
 * Outputs: None.
 * Side Effects: Increments `state.generationId`, clears queues, pauses audio, updates UI state.
 */
function sendPlaybackAck(turnId, seq, status) {
  try {
    const sessionId = state.sessionId;
    const genId = state.generationId;
    const afd = new FormData();
    afd.append("session_id", state.sessionId);
    afd.append("turn_id", String(turnId || ""));
    afd.append("seq", String(seq || 0));
    afd.append("status", status);
    fetch(`${API_BASE}/api/v1/demo/playback-ack`, { method: "POST", body: afd })
      .then(response => response.json()).then(result => {
        if (result.session && sessionId === state.sessionId && genId === state.generationId &&
            result.session.state_version >= state.lastStateVersion) {
          state.lastStateVersion = result.session.state_version;
          renderLessonBanner(result.session, false);
          if (result.advanced && result.session.teaching_state !== "LESSON_COMPLETED") {
            state.pendingInstruction = result.session;
            if (!state.askLiveCount && !state.tutorSpeaking) {
              speakStepInstruction(state.pendingInstruction);
              state.pendingInstruction = null;
            }
          }
        }
      }).catch(() => {});
  } catch {
    // Non-fatal telemetry ack
  }
}

function recordLatencyEvent(turnId, event, clientPerfMs, speechEndWallMs = null, details = {}) {
  const fd = new FormData();
  fd.append("session_id", state.sessionId);
  fd.append("turn_id", String(turnId || ""));
  fd.append("event", event);
  fd.append("client_perf_ms", String(clientPerfMs ?? performance.now()));
  if (speechEndWallMs !== null) fd.append("speech_end_wall_ms", String(speechEndWallMs));
  for (const [key, value] of Object.entries(details || {})) fd.append(key, String(value));
  fetch(`${API_BASE}/api/v1/demo/latency-event`, { method: "POST", body: fd }).catch(() => {});
}

function interruptSpeech(reason = "unknown") {
  flowEvent(state.pendingTurnId, "cancel", {reason, generation: state.generationId});
  const prev = state.generationId;
  state.generationId += 1;
  console.log(`[GEN_ID] ${prev} -> ${state.generationId} reason=${reason}`);
  // Immediately abort all in-flight stream/fallback requests from superseded generations
  for (const [k, ctrl] of state.activeControllers.entries()) {
    if (k <= prev) {
      try { ctrl.abort(reason); } catch { /* ignore */ }
      state.activeControllers.delete(k);
    }
  }
  if (state.tutorSpeaking && state.activeStreamSeq > 0) {
    sendPlaybackAck(state.activeStreamTurn, state.activeStreamSeq, "interrupted");
    state.activeStreamSeq = 0;
  }
  state.pendingInstruction = null;
  state.stepQueue = [];
  state.prefetchedAudio = {};
  state.waitAction = false;
  const audio = el("tutorAudio");
  audio.pause();
  audio.currentTime = 0;
  const wasSpeaking = state.tutorSpeaking;
  state.tutorSpeaking = false;
  if (wasSpeaking && state.active) {
    setStatus(state.paused ? "Paused" : state.muted ? "Muted" : "Listening", state.muted ? "MUTED" : "LISTENING", "");
  } else {
    syncControlStates();
  }
}

let _activeAudioUrl = null;

function setAudioSourceFromBase64(audioEl, b64, mime = "audio/mpeg") {
  if (_activeAudioUrl) {
    URL.revokeObjectURL(_activeAudioUrl);
    _activeAudioUrl = null;
  }
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  const blob = new Blob([bytes], { type: mime });
  _activeAudioUrl = URL.createObjectURL(blob);
  audioEl.src = _activeAudioUrl;
}

/**
 * Purpose: Play tutor audio clip independently of learner microphone mute state.
 * Inputs: b64 (string) — base64 audio payload, genId (number) — generation guard, mime (string).
 * Outputs: None.
 * Side Effects: Updates `tutorAudio` source, plays audio, toggles speaking status and controls.
 */
function playAudio(b64, genId, mime = "audio/mpeg") {
  if (!b64 || genId !== state.generationId || !state.active) {
    console.warn(
      `[AUDIO DROP] resp_genId=${genId} cur_genId=${state.generationId} ` +
      `reason=${!b64 ? "empty_audio" : !state.active ? "session_inactive" : "stale_gen_id"}`
    );
    return;
  }
  const audio = el("tutorAudio");
  audio.pause();
  setAudioSourceFromBase64(audio, b64, mime);
  audio.volume = 1.0;
  audio.muted = false;
  state.tutorSpeaking = true;
  setStatus("Speaking", "TUTOR SPEAKING", "speaking");
  console.log(`[AUDIO PLAY] genId=${genId} mime=${mime} b64_len=${b64.length}`);
  audio.onended = () => {
    state.tutorSpeaking = false;
    if (state.active) {
      setStatus(state.paused ? "Paused" : state.muted ? "Muted" : "Listening", state.muted ? "MUTED" : "OBSERVING", "");
    } else {
      syncControlStates();
    }
  };
  audio.play().catch((err) => {
    console.error(`[AUDIO PLAY ERROR] genId=${genId} mime=${mime}`, err);
    state.tutorSpeaking = false;
    syncControlStates();
  });
}

async function refreshSources() {
  const sources = await window.hunarverseDesktop.listCaptureSources();
  for (const sel of [el("sourceSelect"), el("activeSourceSelect")].filter(Boolean)) {
    const previous = sel.value;
    sel.innerHTML = "";
    const automatic = document.createElement("option");
    automatic.value = "auto";
    automatic.textContent = "Follow active window";
    sel.appendChild(automatic);
    for (const source of sources) {
      const option = document.createElement("option");
      option.value = source.id;
      option.textContent = source.name;
      sel.appendChild(option);
    }
    sel.value = sources.some(source => source.id === previous) ? previous : "auto";
  }
  return sources;
}

async function updateCaptureSource() {
  if (state.userSpeaking || state.askLiveCount > 0 || state.sourceUpdateInFlight) return;
  state.sourceUpdateInFlight = true;
  try {
    const sources = await refreshSources();
    const resolution = await window.hunarverseDesktop.resolveForegroundSource();
    const pickerTrace = {
      foreground_title: resolution.foreground_title,
      foreground_handle: resolution.foreground_handle,
      observer_error: resolution.observer_error,
      reason: resolution.reason,
      candidates: resolution.candidates,
    };
    if (JSON.stringify(pickerTrace) !== JSON.stringify(state.lastPickerTrace)) {
      state.lastPickerTrace = pickerTrace;
      flowEvent(state.flowTurnId || state.pendingTurnId, "capture_picker", pickerTrace);
    }
    const selected = state.manualSourceId
      ? sources.find(source => source.id === state.manualSourceId)
      : resolution;
    const nextId = selected?.id || null;
    const nextTitle = selected?.name || (state.manualSourceId ? "Selected window closed" : "No active external window");
    if (nextId === state.sourceId && nextTitle === state.sourceTitle) return;
    state.sourceId = nextId;
    state.sourceTitle = nextTitle;
    state.captureGeometry = null;
    state.prefetchedAudio = {};
    const title = el("captureSourceTitle");
    if (title) title.textContent = `Your screen: ${nextTitle}`;
    flowEvent(state.flowTurnId || state.pendingTurnId, "capture_source_selected", {
      id: nextId, title: nextTitle, mode: state.manualSourceId ? "manual" : "foreground", reason: selected?.reason,
    });
  } finally {
    state.sourceUpdateInFlight = false;
  }
}

async function tickObservation() {
  if (
    !state.active ||
    state.paused ||
    state.obsInFlight ||
    state.userSpeaking ||
    !state.sourceId
  ) {
    return;
  }
  const tickTurnId = crypto.randomUUID();
  flowEvent(tickTurnId, "trigger", {trigger: "background_tick", endpoint: "/api/v1/rt/live-tick"});
  const jpeg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
  if (!jpeg || jpeg.length === 0) return;

  state.obsInFlight = true;
  const tickGen = state.generationId;
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", state.languageCode || "en-IN");
    fd.append("screenshot", new Blob([jpeg], { type: "image/jpeg" }), "frame.jpg");
    const resp = await fetch(`${API_BASE}/api/v1/rt/live-tick`, { method: "POST", body: fd });
    const data = await resp.json();
    if (data.skipped) return;
    if (data.ui_status === "APPLICATION_MISMATCH" || data.ui_status === "INSUFFICIENT_EVIDENCE") {
      // Truly stay silent in the background — do NOT overwrite the UI or interrupt active Q&A
      return;
    }
    if (state.userSpeaking || state.tutorSpeaking) return;
    if (data.should_speak && tickGen === state.generationId) {
      const caption = learnerSpeechOnly(data.caption);
      if (!caption) return;
      el("instructionText").textContent = caption;
      if (data.audio_base64) playAudio(data.audio_base64, tickGen);
    }
  } catch {
    setStatus("RETRY", "RECONNECTING", "");
  } finally {
    state.obsInFlight = false;
  }
}

async function startMicVAD() {
  state.micStream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  state.audioCtx = new AudioContext();
  const src = state.audioCtx.createMediaStreamSource(state.micStream);
  state.analyser = state.audioCtx.createAnalyser();
  state.analyser.fftSize = 512;
  src.connect(state.analyser);
  if (String(window.HUNARVERSE_FLAGS?.STREAMING_STT ?? "true").toLowerCase() !== "false") {
    try {
      const wsOrigin = API_BASE.replace(/^http/, "ws");
      const socket = new WebSocket(`${wsOrigin}/ws/demo/stt/${encodeURIComponent(state.sessionId)}`);
      socket.binaryType = "arraybuffer";
      socket.onopen = () => { state.sttSocket = socket; state.sttEnabled = true; };
      socket.onmessage = (message) => {
        try {
          const ev = JSON.parse(message.data);
          const transcriptText = ev.text || ev.transcript || ev.data?.text || ev.data?.transcript || "";
          if (ev.event === "transcript.partial") state.sttPartial = transcriptText;
          if (ev.event === "transcript.partial") flowEvent(state.pendingTurnId, "stt_partial", {text: transcriptText});
          if (ev.event === "transcript.partial" && String(window.HUNARVERSE_FLAGS?.SPECULATIVE_LLM ?? "false").toLowerCase() !== "false") {
            const partial = String(transcriptText).trim();
            if (partial && partial !== state.speculativeTranscript) {
              state.speculativeTranscript = partial;
              if (state.speculativeTimer) clearTimeout(state.speculativeTimer);
              if (state.speculativeController) state.speculativeController.abort("new_partial");
              state.speculativeTimer = setTimeout(async () => {
                const controller = new AbortController();
                state.speculativeController = controller;
                try {
                  const fd = new FormData();
                  fd.append("session_id", state.sessionId);
                  fd.append("transcript", partial);
                  await fetch(`${API_BASE}/api/v1/demo/speculative`, { method: "POST", body: fd, signal: controller.signal });
                } catch { /* candidate is disposable */ }
              }, 250);
            }
          }
          if (ev.event === "transcript.final") {
            flowEvent(state.pendingTurnId, "stt_final", {text: transcriptText});
            state.sttFinal = transcriptText;
            if (state.speculativeController && state.speculativeTranscript !== state.sttFinal.trim()) {
              state.speculativeController.abort("final_differs");
            }
            if (state.sttFinalResolve) { state.sttFinalResolve(state.sttFinal); state.sttFinalResolve = null; }
          }
          if (ev.event === "error") flowEvent(state.pendingTurnId, "stt_error", {message: ev.message, fatal: ev.is_fatal});
          if (ev.event === "error" && ev.is_fatal) state.sttEnabled = false;
        } catch (error) { flowEvent(state.pendingTurnId, "stt_parse_error", {error: String(error)}); }
      };
      socket.onerror = (error) => { flowEvent(state.pendingTurnId, "stt_socket_error", {error: String(error)}); state.sttEnabled = false; };
      const processor = state.audioCtx.createScriptProcessor(4096, 1, 1);
      const silent = state.audioCtx.createGain();
      silent.gain.value = 0;
      processor.onaudioprocess = (event) => {
        if (!state.sttEnabled || !state.userSpeaking || socket.readyState !== WebSocket.OPEN) return;
        const input = event.inputBuffer.getChannelData(0);
        const ratio = state.audioCtx.sampleRate / 16000;
        const out = new Int16Array(Math.floor(input.length / ratio));
        for (let i = 0; i < out.length; i++) {
          const sample = Math.max(-1, Math.min(1, input[Math.floor(i * ratio)]));
          out[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
        }
        socket.send(out.buffer);
      };
      src.connect(processor);
      processor.connect(silent);
      silent.connect(state.audioCtx.destination);
      state.sttProcessor = processor;
    } catch { state.sttEnabled = false; }
  }
  const buf = new Uint8Array(state.analyser.fftSize);

  const loop = () => {
    if (!state.active) return;
    state.analyser.getByteTimeDomainData(buf);
    let sq = 0;
    for (let i = 0; i < buf.length; i++) {
      const v = (buf[i] - 128) / 128;
      sq += v * v;
    }
    const rms = Math.sqrt(sq / buf.length);
    renderWave(
      state.tutorSpeaking ? 0.55 : state.muted || state.paused ? 0 : rms * 3.4,
      state.tutorSpeaking ? "#ff3b4a" : "#fca5a5"
    );

    if (!state.muted && !state.paused) {
      const now = performance.now();
      if (rms >= 0.085) {
        state.silenceStartMs = 0;
        if (!state.userSpeaking) {
          flowEvent(state.flowTurnId, "vad_trigger", {rms, threshold: 0.085, tutor_speaking: state.tutorSpeaking});
          interruptSpeech("vad_barge_in");
          state.chunks = [];
          state.userSpeaking = true;
          state.sttFinal = "";
          state.speculativeTranscript = "";
          state.sttFinalResolve = null;
          state.pendingTurnId = crypto.randomUUID();
          flowEvent(state.pendingTurnId, "trigger", {trigger: "mic", capture_source: state.sourceId, capture_title: state.sourceTitle, selection: state.manualSourceId ? "manual" : "foreground", picker: state.lastPickerTrace});
          if (state.sttEnabled && state.sttSocket?.readyState === WebSocket.OPEN) {
            state.sttSocket.send(JSON.stringify({ event: "speech_start" }));
          }
          state.sttFinalPromise = new Promise(resolve => { state.sttFinalResolve = resolve; });
          state.speechStartFrame = null;
          setStatus("LISTENING", "LEARNER SPEAKING", "listening");
          // 350ms continuous speech debounce -> PREFETCH screen via Gemma 4 WHILE user speaks!
          if (state.prefetchTimer) clearTimeout(state.prefetchTimer);
          if (state.sourceId) {
            const speechGeneration = state.generationId;
            state.prefetchTimer = setTimeout(() => {
              if (!state.userSpeaking || !state.sourceId) return;
              const captureStarted = performance.now();
              window.hunarverseDesktop.captureSourceFrame(state.sourceId).then((jpg) => {
                flowEvent(state.pendingTurnId, "screen_capture", {stage: "speech_start", source: state.sourceId, duration_ms: performance.now() - captureStarted, bytes: jpg?.length || 0});
                recordLatencyEvent(
                  state.pendingTurnId,
                  "screen_capture",
                  performance.now(),
                  null,
                  { stage: "speech_start", duration_ms: performance.now() - captureStarted, bytes: jpg?.length || 0 }
                );
                if (speechGeneration === state.generationId && jpg && jpg.length > 0) {
                  state.speechStartFrame = jpg;
                  const pfd = new FormData();
                  pfd.append("session_id", state.sessionId);
                  pfd.append("client_turn_id", state.pendingTurnId || "");
                  pfd.append("screenshot", new Blob([jpg], { type: "image/jpeg" }), "prefetch.jpg");
                  appendOverlayRect(pfd).then(() => {
                    fetch(`${API_BASE}/api/v1/demo/prefetch-screen`, {
                      method: "POST",
                      body: pfd,
                    }).catch(() => {});
                  });
                }
              });
            }, 350);
          }
          state.mediaRecorder = new MediaRecorder(state.micStream);
          state.mediaRecorder.ondataavailable = (e) => e.data.size > 0 && state.chunks.push(e.data);
          const recordingSession = state.sessionId;
          state.mediaRecorder.onstop = async () => {
            const speechEndedAt = state.speechEndedAt || performance.now();
            if (state.discardNextRecording || !state.active || state.muted) {
              state.discardNextRecording = false;
              state.chunks = [];
              return;
            }
            const blob = new Blob(state.chunks, { type: "audio/webm" });
            const captureStarted = performance.now();
            const endFrame = state.sourceId
              ? await window.hunarverseDesktop.captureSourceFrame(state.sourceId)
              : null;
            flowEvent(state.pendingTurnId, "screen_capture", {stage: "speech_end", source: state.sourceId, duration_ms: performance.now() - captureStarted, bytes: endFrame?.length || 0});
            recordLatencyEvent(
              state.pendingTurnId,
              "screen_capture",
              performance.now(),
              null,
              { stage: "speech_end", duration_ms: performance.now() - captureStarted, bytes: endFrame?.length || 0 }
            );
            if (!state.active || state.muted) return;
            if (blob.size > 800 && state.sessionId === recordingSession) {
              await handleQuestion(blob, state.speechStartFrame, endFrame, speechEndedAt);
            }
          };
          state.mediaRecorder.start();
        }
      } else if (state.userSpeaking) {
        if (!state.silenceStartMs) state.silenceStartMs = now;
        else if (now - state.silenceStartMs >= 1000) {
          state.userSpeaking = false;
          state.speechEndedAt = performance.now() - (now - state.silenceStartMs);
          recordLatencyEvent(
            state.pendingTurnId,
            "endpointing",
            state.speechEndedAt,
            Date.now(),
            { silence_ms: now - state.speechEndedAt }
          );
          state.silenceStartMs = 0;
          if (state.sttEnabled && state.sttSocket?.readyState === WebSocket.OPEN) {
            state.sttSocket.send(JSON.stringify({ event: "speech_end" }));
          }
          if (state.mediaRecorder && state.mediaRecorder.state === "recording") state.mediaRecorder.stop();
        }
      }
    }
    state.vadRaf = requestAnimationFrame(loop);
  };
  state.vadRaf = requestAnimationFrame(loop);
}

async function appendOverlayRect(fd) {
  try {
    if (window.hunarverseDesktop.getOverlayRect) {
      const rect = await window.hunarverseDesktop.getOverlayRect();
      if (Array.isArray(rect) && rect.length === 4) {
        fd.append("overlay_rect", JSON.stringify([rect]));
      }
    }
    if (window.hunarverseDesktop.getCaptureGeometry && state.sourceId) {
      state.captureGeometry = await window.hunarverseDesktop.getCaptureGeometry(state.sourceId);
      if (state.captureGeometry) fd.append("capture_geometry", JSON.stringify(state.captureGeometry));
    }
  } catch {
    // Non-fatal fallback
  }
}

function showStepAnnotations(anns, clearExplicit = true) {
  if (!window.hunarverseDesktop.updateAnnotations) return;
  if (state.highlightsHidden) {
    if (state.annClearTimer) clearTimeout(state.annClearTimer);
    if (window.hunarverseDesktop.clearAnnotations) window.hunarverseDesktop.clearAnnotations();
    return;
  }
  if (Array.isArray(anns) && anns.length > 0) {
    if (state.annClearTimer) clearTimeout(state.annClearTimer);
    const withGeometry = state.captureGeometry
      ? anns.map((ann) => ({ ...ann, capture_geometry: state.captureGeometry }))
      : anns;
    const displaySize = state.captureGeometry?.display_size;
    flowEvent(state.flowTurnId, "annotation_draw", {annotations: withGeometry.map(ann => ({
      box: ann.normalized_box,
      label: ann.badge_label,
      drawn_position: displaySize && ann.normalized_box ? {
        x1: Math.round(ann.normalized_box.nx1 * displaySize.width),
        y1: Math.round(ann.normalized_box.ny1 * displaySize.height),
        x2: Math.round(ann.normalized_box.nx2 * displaySize.width),
        y2: Math.round(ann.normalized_box.ny2 * displaySize.height),
      } : null,
    })), geometry: state.captureGeometry, hidden: false});
    window.hunarverseDesktop.updateAnnotations(withGeometry);
    state.annClearTimer = setTimeout(() => {
      state.annClearTimer = null;
      window.hunarverseDesktop.clearAnnotations();
    }, 9000);
  } else if (clearExplicit) {
    flowEvent(state.flowTurnId, "annotation_draw", {reason: "no_box_or_explicit_clear"});
    if (state.annClearTimer) clearTimeout(state.annClearTimer);
    if (window.hunarverseDesktop.clearAnnotations) window.hunarverseDesktop.clearAnnotations();
  }
  // When anns is empty AND clearExplicit is false, preserve existing highlight for same objective!
}

const pendingStepAudio = new Map();

function prefetchStepAudio(stepIdx, sayText, genId) {
  const key = JSON.stringify([state.sessionId, genId, stepIdx, state.languageCode, sayText]);
  if (!pendingStepAudio.has(key)) {
    pendingStepAudio.set(key, fetchStepAudio(stepIdx, sayText, genId).finally(() => pendingStepAudio.delete(key)));
  }
  return pendingStepAudio.get(key);
}

async function fetchStepAudio(stepIdx, sayText, genId) {
  const learnerSpeech = learnerSpeechOnly(sayText);
  if (!learnerSpeech || genId !== state.generationId || !state.active) return null;
  try {
    const resp = await fetch(`${API_BASE}/api/v1/demo/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: state.sessionId,
        text: learnerSpeech,
        language: state.languageCode || "en-IN",
      }),
    });
    if (!resp.ok || genId !== state.generationId) return null;
    const data = await resp.json();
    const pair = data.audio_base64
      ? { b64: data.audio_base64, mime: data.audio_mime_type || data.audio_mime || "audio/mpeg" }
      : null;
    if (pair) {
      console.log(`[SPEAK RECV] stepIdx=${stepIdx} genId=${genId} mime=${pair.mime} b64_len=${pair.b64.length}`);
    }
    if (pair && genId === state.generationId) {
      state.prefetchedAudio[stepIdx] = pair;
    }
    return pair;
  } catch {
    return null;
  }
}

function playStepQueue(steps, firstAudioB64, firstMime, genId, turnSeq, firstPlaying) {
  if (!Array.isArray(steps) || steps.length === 0 || genId !== state.generationId) return;
  state.stepQueue = steps.slice();
  state.queueFrameLuma = null;
  if (state.sourceId) {
    window.hunarverseDesktop.captureSourceFrame(state.sourceId).then(async (jpg) => {
      const luma = await decodeDownscaledLuma(jpg);
      if (genId === state.generationId) state.queueFrameLuma = luma;
    }).catch(() => {});
  }
  state.prefetchedAudio = firstAudioB64
    ? { 0: { b64: firstAudioB64, mime: firstMime || "audio/mpeg" } }
    : {};
  state.waitAction = false;

  const playIdx = async (idx) => {
    if (genId !== state.generationId || idx >= state.stepQueue.length) {
      state.stepQueue = [];
      return;
    }
    const step = state.stepQueue[idx];
    const stepSay = learnerSpeechOnly(step.say);
    if (!stepSay) {
      console.warn("[SPEECH DROP] cached step contained no learner_speech");
      state.stepQueue = [];
      return;
    }
    const deliveredKey = `${genId}:${idx}:${stepSay.slice(0, 48)}`;
    if (deliveredKey && deliveredKey === state.lastDeliveredAudioKey) {
      console.log(`[AUDIO DEDUP] skipped duplicate playback key=${deliveredKey}`);
      return;
    }
    state.lastDeliveredAudioKey = deliveredKey;
    el("instructionText").textContent = stepSay;
    if (stepSay) state.lastTutorReply = stepSay;
    syncControlStates();
    // Downscaled pixel diff excluding our own overlay (tolerates cursor blink, no warm-ocr dep!)
    let frameStale = false;
    if (idx > 0 && state.queueFrameLuma && state.sourceId) {
      try {
        const curJpg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
        const curLuma = await decodeDownscaledLuma(curJpg);
        const ovRect = window.hunarverseDesktop.getOverlayRect
          ? await window.hunarverseDesktop.getOverlayRect()
          : null;
        const diff = meanAbsDiffExcludingOverlay(state.queueFrameLuma, curLuma, ovRect);
        frameStale = diff >= FRAME_DIFF_THRESHOLD;
        console.log(
          `[FRAME DIFF:step] idx=${idx} diff=${diff.toFixed(5)} threshold=${FRAME_DIFF_THRESHOLD} stale=${frameStale}`
        );
      } catch {
        frameStale = false;
      }
    }
    if (genId !== state.generationId) return;
    showStepAnnotations(frameStale ? [] : (step.annotations || []));

    // While current step plays, prefetch next step audio if NEXT === CONTINUE
    const hasNext = idx + 1 < state.stepQueue.length && step.next_mode === "CONTINUE";
    if (hasNext) {
      prefetchStepAudio(idx + 1, state.stepQueue[idx + 1].say, genId);
    }

    let media = state.prefetchedAudio[idx];
    if (!media && state.active && !(idx === 0 && firstAudioB64)) {
      media = await prefetchStepAudio(idx, step.say, genId);
    }
    if (genId !== state.generationId || !state.active) return;

    const finishStep = (completed = true) => {
      if (genId !== state.generationId || !state.active) return;
      state.tutorSpeaking = false;
      if (turnSeq) sendPlaybackAck(turnSeq, idx + 1, completed ? "playback_completed" : "interrupted");
      state.activeStreamSeq = 0;
      if (!completed) {
        state.stepQueue = [];
        syncControlStates();
        return;
      }
      if (hasNext) {
        playIdx(idx + 1);
      } else if (step.next_mode === "WAIT_ACTION") {
        state.stepQueue = [];
        state.waitAction = true;
        state.lastActionInstruction = step.say || "";
        state.waitActionLuma = state.queueFrameLuma || _lastWarmLuma;
        setStatus(state.muted ? "Muted" : "Listening", "WAITING FOR ACTION", "");
      } else {
        state.stepQueue = [];
        setStatus(state.paused ? "Paused" : state.muted ? "Muted" : "Listening", state.muted ? "MUTED" : "LISTENING", "");
      }
    };

    if (!media || !media.b64) {
      finishStep(false);
      return;
    }
    const audio = el("tutorAudio");
    audio.pause();
    setAudioSourceFromBase64(audio, media.b64, media.mime);
    audio.volume = 1.0;
    audio.muted = false;
    state.tutorSpeaking = true;
    setStatus("Speaking", `STEP ${idx + 1}/${state.stepQueue.length}`, "speaking");
    console.log(
      `[AUDIO PLAY:step] idx=${idx} genId=${genId} mime=${media.mime} b64_len=${media.b64.length}`
    );
    state.activeStreamTurn = turnSeq;
    state.activeStreamSeq = idx + 1;
    audio.onplaying = () => {
      audio.onplaying = null;
      if (genId !== state.generationId) return;
      if (idx === 0 && firstPlaying) firstPlaying();
      if (turnSeq) sendPlaybackAck(turnSeq, idx + 1, "playback_started");
    };
    audio.onended = () => finishStep();
    audio.play().catch((err) => {
      console.error(`[AUDIO PLAY ERROR:step] idx=${idx} genId=${genId} mime=${media.mime}`, err);
      finishStep(false);
    });
  };

  playIdx(0);
}

async function handleQuestion(blob, startFrame, endFrame, speechEndedAt = performance.now()) {
  const utteranceId = state.pendingTurnId || crypto.randomUUID();
  state.flowTurnId = utteranceId;
  state.pendingTurnId = null;
  const speechEndWallMs = Date.now();
  flowEvent(utteranceId, "speech_end", {trigger: "mic"}, speechEndWallMs - (performance.now() - speechEndedAt));
  recordLatencyEvent(utteranceId, "speech_end", speechEndedAt, speechEndWallMs);
  const genId = state.generationId;
  state.askLiveCount += 1;
  const controller = new AbortController();
  state.activeControllers.set(genId, controller);
  let inactivityTimer = setTimeout(() => controller.abort("stream_inactivity_timeout"), 45000);
  const resetInactivity = () => {
    clearTimeout(inactivityTimer);
    inactivityTimer = setTimeout(() => controller.abort("stream_inactivity_timeout"), 45000);
  };
  const overallTimer = setTimeout(() => controller.abort("stream_overall_timeout"), 45000);
  let anyPhraseDelivered = false;
  let fallbackMeta = null;
  setStatus("Thinking", "UNDERSTANDING", "thinking");
  try {
    if ((!startFrame || startFrame.length === 0) && (!endFrame || endFrame.length === 0)) {
      const prompt = state.languageCode?.startsWith("hi")
        ? "मुझे आपकी स्क्रीन नहीं दिख रही। कृपया स्क्रीन स्रोत की सूची से वह विंडो चुनें जिस पर आप काम कर रहे हैं।"
        : "I can't see your screen yet. Please choose the window you're working in from the screen source list.";
      flowEvent(utteranceId, "capture_required", {reason: "no_captured_frame", picker: state.lastPickerTrace});
      el("instructionText").textContent = prompt;
      state.lastTutorReply = prompt;
      setStatus("Choose window", "SCREEN SOURCE NEEDED", "");
      const media = await fetchStepAudio(0, prompt, genId);
      if (media?.b64 && genId === state.generationId) playAudio(media.b64, genId, media.mime);
      return;
    }
    if (state.sttEnabled && state.sttFinalPromise) {
      await Promise.race([
        state.sttFinalPromise,
        new Promise(resolve => setTimeout(resolve, 800)),
      ]);
    }
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", state.languageCode || "en-IN");
    fd.append("audio", blob, "q.webm");
    fd.append("client_turn_id", utteranceId);
    fd.append("client_speech_end_perf_ms", String(speechEndedAt));
    fd.append("client_speech_end_wall_ms", String(speechEndWallMs));
    if (state.sttFinal && String(window.HUNARVERSE_FLAGS?.STREAMING_STT ?? "true").toLowerCase() !== "false") {
      fd.append("precomputed_transcript", state.sttFinal);
    }
    flowEvent(utteranceId, "stt_path", {path: state.sttFinal ? "realtime_ws" : "rest_fallback", reason: state.sttFinal ? null : "no_final_ws_transcript"});
    await appendOverlayRect(fd);
    if (startFrame && startFrame.length > 0) {
      fd.append("frame_start", new Blob([startFrame], { type: "image/jpeg" }), "start.jpg");
    }
    if (endFrame && endFrame.length > 0) {
      fd.append("frame_end", new Blob([endFrame], { type: "image/jpeg" }), "end.jpg");
    }

    // Try Module 26.6.1 SSE streaming endpoint first; fall back once ONLY if zero phrases played
    let needFallback = false;
    let fallbackReason = "";
    try {
      flowEvent(utteranceId, "endpoint", {path: "/api/v1/demo/ask-live-stream"});
      const sResp = await fetch(`${API_BASE}/api/v1/demo/ask-live-stream`, {
        method: "POST",
        body: fd,
        signal: controller.signal,
      });
      if (!sResp.ok || !sResp.body) {
        needFallback = true;
        fallbackReason = !sResp.ok ? `stream_http_${sResp.status}` : "stream_body_missing";
        flowEvent(utteranceId, "stream_fallback", {reason: fallbackReason});
        console.warn(`[STREAM FALLBACK -> ask-live] reason=${fallbackReason}`);
        console.warn(`[STREAM FALLBACK UI] reason=${fallbackReason}`);
      } else {
        const reader = sResp.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        const streamQueue = [];
        let playingStream = false;
        let nextMode = null;
        const armActionCheck = () => {
          if (nextMode === "WAIT_ACTION" && !playingStream && !streamQueue.length && genId === state.generationId) {
            state.waitAction = true;
            state.lastActionInstruction = state.lastTutorReply;
            state.waitActionLuma = _lastWarmLuma;
          }
        };

        const drainStreamQueue = () => {
          if (playingStream || genId !== state.generationId || !state.active) return;
          const next = streamQueue.shift();
          if (!next) return;
          playingStream = true;
          const learnerSpeech = learnerSpeechOnly(next.say_text);
          if (!learnerSpeech) {
            console.warn("[SPEECH DROP] stream phrase contained no learner_speech");
            playingStream = false;
            drainStreamQueue();
            return;
          }
          el("instructionText").textContent = learnerSpeech;
          flowEvent(utteranceId, "caption", {text: learnerSpeech, seq: next.seq});
          state.lastTutorReply = learnerSpeech;
          showStepAnnotations(next.annotations || [], Boolean(next.clear_annotations));
          const audio = el("tutorAudio");
          audio.pause();
          setAudioSourceFromBase64(audio, next.audio_base64, next.audio_mime || "audio/mpeg");
          audio.volume = 1.0;
          audio.muted = false;
          state.tutorSpeaking = true;
          state.activeStreamSeq = Number(next.seq || 0);
          audio.onplaying = () => {
            audio.onplaying = null;
            if (genId === state.generationId && state.activeStreamSeq === next.seq) {
              if (next.seq === 1) {
                const elapsed = performance.now() - speechEndedAt;
                recordLatencyEvent(utteranceId, "playback_start", performance.now(), speechEndWallMs);
              flowEvent(utteranceId, "playback_start", {seq: next.seq});
                console.info("[TUTOR FIRST PLAYING]", utteranceId, next.turn_seq, elapsed);
              }
              sendPlaybackAck(next.turn_seq, next.seq, "playback_started");
            }
          };
          state.activeStreamTurn = next.turn_seq;
          setStatus("Speaking", "TUTOR SPEAKING", "speaking");
          audio.onended = () => {
            const finishedSeq = state.activeStreamSeq;
            state.activeStreamSeq = 0;
            if (finishedSeq > 0) sendPlaybackAck(next.turn_seq, finishedSeq, "playback_completed");
            playingStream = false;
            if (streamQueue.length > 0 && genId === state.generationId && state.active) {
              drainStreamQueue();
            } else {
              state.tutorSpeaking = false;
              armActionCheck();
              if (state.active) {
                setStatus(
                  state.paused ? "Paused" : state.muted ? "Muted" : "Listening",
                  state.muted ? "MUTED" : "LISTENING",
                  ""
                );
              } else {
                syncControlStates();
              }
            }
          };
          audio.play().catch((err) => {
            console.error("[STREAM AUDIO PLAY ERROR]", err);
            sendPlaybackAck(next.turn_seq, next.seq, "interrupted");
            streamQueue.length = 0;
            playingStream = false;
            state.tutorSpeaking = false;
            drainStreamQueue();
          });
        };

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          resetInactivity();
          if (genId !== state.generationId || !state.active) {
            controller.abort("barge_in");
            break;
          }
          buf += decoder.decode(value, { stream: true });
          const frames = buf.split("\n\n");
          buf = frames.pop() || "";
          for (const frame of frames) {
            const line = frame.trim();
            if (!line.startsWith("data: ")) continue;
            let ev;
            try { ev = JSON.parse(line.slice(6)); } catch (error) { flowEvent(utteranceId, "sse_parse_error", {error: String(error), stack: error?.stack, raw: line.slice(0, 500)}); continue; }
            if (ev.type === "error") {
              if (ev.fallback_allowed && !anyPhraseDelivered) {
                needFallback = true;
                fallbackReason = ev.fallback_reason || ev.detail || "stream_error";
                fallbackMeta = ev;
                flowEvent(utteranceId, "stream_fallback", {reason: fallbackReason, error: ev.detail});
                console.warn(
                  `[STREAM FALLBACK -> ask-live] reason=${fallbackReason} ` +
                  `reuse_stt=${Boolean(ev.transcript)}`
                );
                console.warn(`[STREAM FALLBACK UI] reason=${fallbackReason}`);
              }
            } else if (ev.type === "phrase" && ev.audio_base64 && genId === state.generationId) {
              anyPhraseDelivered = true;
              if (ev.language_code && ev.language_code !== state.languageCode) {
                state.prefetchedAudio = {};
                state.languageCode = ev.language_code;
              }
              streamQueue.push(ev);
              drainStreamQueue();
            } else if (ev.type === "done") {
              nextMode = ev.next_mode;
              armActionCheck();
              if (ev.state_version && ev.state_version >= state.lastStateVersion) {
                state.lastStateVersion = ev.state_version;
              }
              if (ev.language_code) state.languageCode = ev.language_code;
              console.log(
                `[STREAM DONE] phrases=${ev.phrases_emitted} ttft=${ev.ttft_ms}ms ` +
                `first_phrase=${ev.first_phrase_ms}ms total=${ev.total_ms}ms`
              );
            }
          }
        }
        if (!needFallback && (anyPhraseDelivered || genId !== state.generationId || !state.active)) {
          return;
        }
        if (!needFallback && !anyPhraseDelivered) {
          if (state.active) setStatus(state.paused ? "Paused" : state.muted ? "Muted" : "Listening", "OBSERVING", "");
          return;
        }
      }
    } catch (streamErr) {
      if (anyPhraseDelivered || genId !== state.generationId || !state.active) {
        return;
      }
      console.warn("[STREAM FALLBACK -> ask-live]", streamErr);
      fallbackReason = streamErr?.message || streamErr?.name || "stream_request_error";
      flowEvent(utteranceId, "stream_exception", {reason: fallbackReason, stack: streamErr?.stack});
      console.warn(`[STREAM FALLBACK UI] reason=${fallbackReason}`);
      needFallback = true;
    }

    if (!needFallback) return;
    flowEvent(utteranceId, "endpoint", {path: "/api/v1/demo/ask-live", fallback_reason: fallbackReason});

    // Reuse completed STT from streaming fallback to avoid double transcription!
    if (fallbackMeta && fallbackMeta.transcript) {
      fd.append("precomputed_transcript", String(fallbackMeta.transcript));
      if (fallbackMeta.det_lang) fd.append("precomputed_det_lang", String(fallbackMeta.det_lang));
      if (fallbackMeta.det_prob !== undefined && fallbackMeta.det_prob !== null) {
        fd.append("precomputed_det_prob", String(fallbackMeta.det_prob));
      }
      if (fallbackMeta.stt_ms !== undefined && fallbackMeta.stt_ms !== null) {
        fd.append("precomputed_stt_ms", String(fallbackMeta.stt_ms));
      }
    }

    // Non-streaming fallback path (preserved verbatim)
    const res = await (
      await fetch(`${API_BASE}/api/v1/demo/ask-live`, {
        method: "POST",
        body: fd,
        signal: controller.signal,
      })
    ).json();
    console.info(`[ASK-LIVE FALLBACK ACTIVE] reason=${fallbackReason || "unspecified"}`);
    console.log(
      `[ASK-LIVE RECV] resp_genId=${genId} cur_genId=${state.generationId} ` +
      `mime=${res.audio_mime_type || res.audio_mime || "missing"} ` +
      `b64_len=${(res.audio_base64 || "").length}`
    );
    if (!res.transcript || genId !== state.generationId || !state.active) {
      console.warn(
        `[AUDIO DROP] resp_genId=${genId} cur_genId=${state.generationId} ` +
        `reason=${!res.transcript ? "empty_transcript" : !state.active ? "session_inactive" : "stale_gen_id"}`
      );
      if (state.active) setStatus(state.paused ? "Paused" : state.muted ? "Muted" : "Listening", "OBSERVING", "");
      return;
    }
    if (res.state_version && res.state_version < state.lastStateVersion) {
      console.warn(
        `[STATE_VERSION DROP] resp_v=${res.state_version} cur_v=${state.lastStateVersion}`
      );
      return;
    }
    if (res.state_version) state.lastStateVersion = res.state_version;
    if (res.language_code && res.language_code !== state.languageCode) {
      state.prefetchedAudio = {};
      state.languageCode = res.language_code;
      console.log(`[LANG SYNC] overlay switched to ${res.language_code} (old audio discarded)`);
    } else if (res.language_code) {
      state.languageCode = res.language_code;
    }
    if (Array.isArray(res.steps) && res.steps.length > 0) {
      playStepQueue(res.steps, res.audio_base64, res.audio_mime || "audio/mpeg", genId, res.turn_seq,
        () => console.info("[TUTOR FIRST PLAYING]", utteranceId, res.turn_seq, performance.now() - speechEndedAt));
    } else {
      const learnerSpeech = learnerSpeechOnly(res.answer);
      el("instructionText").textContent = learnerSpeech;
      flowEvent(utteranceId, "caption", {text: learnerSpeech, source: "fallback"});
      state.lastTutorReply = learnerSpeech;
      showStepAnnotations(res.annotations || []);
      if (learnerSpeech && res.audio_base64) playAudio(res.audio_base64, genId, res.audio_mime || "audio/wav");
      else syncControlStates();
    }
  } catch (err) {
    flowEvent(utteranceId, "overlay_exception", {error: String(err), stack: err?.stack});
    console.error("[HANDLE QUESTION ERROR]", err);
    if (state.active && !anyPhraseDelivered) {
      setStatus(
        err && err.name === "AbortError" ? "Listening" : "Error",
        err && err.name === "AbortError" ? "TIMED OUT — RETRY" : "ERROR",
        err && err.name === "AbortError" ? "listening" : "error"
      );
    }
  } finally {
    clearTimeout(inactivityTimer);
    clearTimeout(overallTimer);
    if (state.activeControllers.get(genId) === controller) {
      state.activeControllers.delete(genId);
    }
    state.askLiveCount = Math.max(0, state.askLiveCount - 1);
    if (!state.askLiveCount && state.pendingInstruction?.session_id === state.sessionId && genId === state.generationId) {
      speakStepInstruction(state.pendingInstruction);
      state.pendingInstruction = null;
    }
  }
}

async function startLiveCall() {
  state.manualSourceId = el("sourceSelect").value === "auto" ? null : el("sourceSelect").value;
  el("activeSourceSelect").value = state.manualSourceId || "auto";
  await updateCaptureSource();
  state.sourceTimer = setInterval(() => updateCaptureSource().catch(error => console.warn("[SOURCE FOLLOW ERROR]", error)), 1200);
  state.active = true;
  state.paused = false;
  state.endingSession = false;
  state.discardNextRecording = false;
  el("setupPane").classList.add("hidden");
  el("activePane").classList.remove("hidden");
  setStatus(state.muted ? "Muted" : "Listening", "OBSERVING", "");

  try {
    await startMicVAD();
  } catch {
    el("instructionText").textContent = "Mic permission denied; screen observation is still live.";
  }
  // Background RapidOCR live-tick polling disabled — Gemma 4 speech-start prefetch is active!
  state.obsTimer = null;
}

/**
 * Purpose: Idempotently end the active live session, clean up media/timers/annotations, and stop the backend lesson.
 * Inputs: None (reads `state`).
 * Outputs: Promise<void>.
 * Side Effects: Clears overlays, stops mic/recorder/polling, bumps generationId, posts stop action to backend, resets UI.
 */
async function endLiveCall() {
  if (state.endingSession) return;
  state.endingSession = true;
  if (state.sourceTimer) { clearInterval(state.sourceTimer); state.sourceTimer = null; }
  const lessonSessionId = state.activeLesson ? state.activeLesson.session_id : null;

  state.active = false;
  state.paused = false;
  state.userSpeaking = false;
  state.waitAction = false;
  state.askLiveCount = 0;
  state.lastDeliveredAudioKey = "";
  state.discardNextRecording = true;

  if (state.prefetchTimer) { clearTimeout(state.prefetchTimer); state.prefetchTimer = null; }
  if (state.settleTimer) { clearTimeout(state.settleTimer); state.settleTimer = null; }
  if (state.annClearTimer) { clearTimeout(state.annClearTimer); state.annClearTimer = null; }
  if (state.obsTimer) { clearInterval(state.obsTimer); state.obsTimer = null; }
  if (state.vadRaf) { cancelAnimationFrame(state.vadRaf); state.vadRaf = null; }

  interruptSpeech("end_call");

  if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
    try { state.mediaRecorder.stop(); } catch { /* ignore */ }
  }
  state.mediaRecorder = null;
  state.chunks = [];
  if (state.micStream) {
    state.micStream.getTracks().forEach((t) => t.stop());
    state.micStream = null;
  }
  if (state.audioCtx) {
    if (state.sttProcessor) {
      state.sttProcessor.disconnect();
      state.sttProcessor = null;
    }
    if (state.sttSocket) {
      try { state.sttSocket.send(JSON.stringify({ event: "end" })); } catch {}
      state.sttSocket.close();
      state.sttSocket = null;
    }
    state.audioCtx.close().catch(() => {});
    state.audioCtx = null;
  }
  state.analyser = null;

  if (window.hunarverseDesktop.clearAnnotations) {
    try { await window.hunarverseDesktop.clearAnnotations(); } catch { /* non-fatal */ }
  }

  state.activeLesson = null;
  state.lastTutorReply = "";
  _lastSpokenStepKey = "";
  el("lessonBanner").classList.add("hidden");
  el("activePane").classList.add("hidden");
  el("setupPane").classList.remove("hidden");
  el("pauseBtn").textContent = "Pause";
  el("pauseBtn").classList.remove("active-toggle");
  el("instructionText").textContent = "Session ended. Select a screen and start when ready.";
  setStatus("Idle", "READY", "idle");

  if (lessonSessionId) {
    try {
      await fetch(`${API_BASE}/api/v1/cp3/sessions/${lessonSessionId}/action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "stop" }),
      });
    } catch (err) {
      console.warn("[END SESSION] backend stop failed:", err);
    }
  }
  state.endingSession = false;
}

/**
 * Purpose: Toggle learner microphone capture without interrupting or muting tutor speech playback.
 * Inputs: None (toggles `state.muted`).
 * Outputs: None.
 * Side Effects: Stops active recording if muting mid-utterance and updates mic button/status badge.
 */
function toggleMute() {
  state.muted = !state.muted;
  const mb = el("muteBtn");
  mb.textContent = state.muted ? "Unmute mic" : "Mute mic";
  mb.classList.toggle("active-toggle", state.muted);
  if (state.muted) {
    if (state.prefetchTimer) { clearTimeout(state.prefetchTimer); state.prefetchTimer = null; }
    if (state.userSpeaking) {
      state.userSpeaking = false;
      state.silenceStartMs = 0;
      state.discardNextRecording = true;
      if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
        try { state.mediaRecorder.stop(); } catch { /* ignore */ }
      }
    }
  }
  if (!state.tutorSpeaking && !state.paused && state.active) {
    setStatus(state.muted ? "Muted" : "Listening", state.muted ? "MIC MUTED" : "LISTENING", "");
  } else {
    updateLessonHeader();
    syncControlStates();
  }
}

function toggleHighlights() {
  state.highlightsHidden = !state.highlightsHidden;
  const hb = el("highlightsBtn");
  if (hb) {
    hb.textContent = state.highlightsHidden ? "Show highlights" : "Hide highlights";
    hb.classList.toggle("active-toggle", state.highlightsHidden);
  }
  if (state.highlightsHidden && window.hunarverseDesktop.clearAnnotations) {
    window.hunarverseDesktop.clearAnnotations();
  }
}

window.hunarverseDesktop.onShortcutMute(toggleMute);
window.hunarverseDesktop.onShortcutPTT(() => {
  if (state.active) interruptSpeech("ptt");
  else startLiveCall();
});

el("startLiveBtn").addEventListener("click", startLiveCall);
el("muteBtn").addEventListener("click", toggleMute);
if (el("stopSpeakingBtn")) {
  el("stopSpeakingBtn").addEventListener("click", () => interruptSpeech("stop_btn"));
}
if (el("highlightsBtn")) {
  el("highlightsBtn").addEventListener("click", toggleHighlights);
}
if (el("moreOptionsBtn")) {
  el("moreOptionsBtn").addEventListener("click", () => {
    el("moreOptionsPane").classList.toggle("hidden");
  });
}
if (el("consoleBtn")) {
  el("consoleBtn").addEventListener("click", () => {
    if (window.hunarverseDesktop.openConsole) {
      window.hunarverseDesktop.openConsole();
    }
  });
}
el("pauseBtn").addEventListener("click", () => {
  state.paused = !state.paused;
  el("pauseBtn").textContent = state.paused ? "Resume" : "Pause";
  el("pauseBtn").classList.toggle("active-toggle", state.paused);
  setStatus(state.paused ? "Paused" : "Live", state.paused ? "PAUSED" : "OBSERVING", state.paused ? "paused" : "");
  if (state.activeLesson) {
    sendSessionAction(state.paused ? "pause" : "resume");
  }
});
el("endCallBtn").addEventListener("click", endLiveCall);
el("collapseBtn").addEventListener("click", () => {
  state.expanded = !state.expanded;
  el("expandedBody").classList.toggle("hidden", !state.expanded);
  window.hunarverseDesktop.setExpanded(state.expanded);
});
el("endBtn").addEventListener("click", () => window.hunarverseDesktop.quit());

let _lastSpokenStepKey = "";

async function annotateCurrentLessonStep(sess) {
  if (!sess || !state.sourceId || !window.hunarverseDesktop.updateAnnotations || state.highlightsHidden) return;
  try {
    const jpeg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
    if (!jpeg || jpeg.length === 0) return;
    const fd = new FormData();
    fd.append("screenshot", new Blob([jpeg], { type: "image/jpeg" }), "step.jpg");
    await appendOverlayRect(fd);
    const resp = await fetch(
      `${API_BASE}/api/v1/cp3/sessions/${sess.session_id}/annotate-current`,
      { method: "POST", body: fd }
    );
    if (!resp.ok) return;
    const data = await resp.json();
    if (Array.isArray(data.annotations) && data.annotations.length > 0) {
      if (state.annClearTimer) clearTimeout(state.annClearTimer);
      const withGeometry = state.captureGeometry
        ? data.annotations.map((ann) => ({ ...ann, capture_geometry: state.captureGeometry }))
        : data.annotations;
      window.hunarverseDesktop.updateAnnotations(withGeometry);
      state.annClearTimer = setTimeout(() => {
        state.annClearTimer = null;
        window.hunarverseDesktop.clearAnnotations();
      }, 9000);
    }
  } catch {
    // Non-fatal annotation error; speech continues smoothly
  }
}

async function speakStepInstruction(sess) {
  if (
    !sess ||
    !(sess.learner_speech || sess.current_instruction) ||
    state.askLiveCount > 0 ||
    state.tutorSpeaking ||
    state.stepQueue.length > 0
  ) {
    return;
  }
  const key = `${sess.session_id}:${sess.current_step_id}:${sess.retry_count}`;
  if (key === _lastSpokenStepKey) return;
  _lastSpokenStepKey = key;
  // Annotate screen in parallel while generating/playing spoken instruction!
  annotateCurrentLessonStep(sess);
  try {
    const genId = state.generationId;
    const langCode = (sess.language_config && sess.language_config.speech_synthesis_language)
      || sess.language
      || state.languageCode
      || "en-IN";
    const speakText = learnerSpeechOnly(sess.learner_speech || sess.current_instruction);
    if (!speakText) return;
    state.languageCode = langCode;
    const resp = await fetch(`${API_BASE}/api/v1/demo/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sess.session_id,
        text: speakText,
        language: langCode,
      }),
    });
    if (!resp.ok) return;
    const data = await resp.json();
    const mime = data.audio_mime_type || data.audio_mime || "audio/mpeg";
    console.log(
      `[STEP SPEAK RECV] genId=${genId} mime=${mime} b64_len=${(data.audio_base64 || "").length}`
    );
    if (data.audio_base64) {
      playAudio(data.audio_base64, genId, mime);
    }
  } catch {
    // Non-fatal TTS error; caption text is already visible
  }
}

function renderLessonBanner(sess, autoSpeak = false) {
  if (!sess) return;
  if (sess.session_id !== state.sessionId) {
    if (state.activeLesson) {
      interruptSpeech("session_switch");
      clearTimeout(state.prefetchTimer);
      _lastWarmLuma = null;
      state.speechStartFrame = null;
    }
    // New session starts its own state_version sequence from 1!
    state.lastStateVersion = 0;
  }
  state.activeLesson = sess;
  state.sessionId = sess.session_id;
  if (sess.language_config && sess.language_config.speech_synthesis_language) {
    state.languageCode = sess.language_config.speech_synthesis_language;
  } else if (sess.language) {
    state.languageCode = sess.language;
  }
  const stepTitle = el("lessonStepTitle");
  if (stepTitle) {
    const titlePart = sess.lesson_title || sess.target_skill || "Lesson";
    stepTitle.textContent = `Step ${sess.current_step_index} of ${sess.total_steps}: ${titlePart}`;
  }
  const banner = el("lessonBanner");
  if (banner) {
    banner.classList.remove("hidden");
    el("lessonMeta").textContent = `${sess.target_skill} • M${sess.module_index}: ${sess.lesson_title}`;
    el("lessonStepMeta").textContent = `${sess.teaching_state} • ${sess.connection_stage}`;
  }
  const moreMeta = el("moreMetaText");
  if (moreMeta) {
    moreMeta.textContent = `${sess.target_skill || "Active"} • ${sess.connection_stage || "CONNECTED"}`;
  }
  if (sess.learner_speech || sess.current_instruction) {
    el("instructionText").textContent = learnerSpeechOnly(sess.learner_speech || sess.current_instruction);
  }
  if (autoSpeak) {
    speakStepInstruction(sess);
  }
}

let pendingBinding = null;

function bindActiveTeachingSession() {
  if (!pendingBinding) {
    pendingBinding = bindLatestTeachingSession().finally(() => { pendingBinding = null; });
  }
  return pendingBinding;
}

async function bindLatestTeachingSession() {
  try {
    let binding = { sessionId: null, bindingToken: null };
    if (window.hunarverseDesktop.getLaunchBinding) {
      binding = await window.hunarverseDesktop.getLaunchBinding();
    }
    let targetId = binding.sessionId;
    let targetToken = binding.bindingToken || null;
    let latest = { active: false, session: null };
    if (!targetId && API_BASE.startsWith("http://127.0.0.1:")) {
      const latestResp = await fetch(`${API_BASE}/api/v1/cp3/sessions/latest`);
      latest = await latestResp.json();
      targetId = latest.session?.session_id || null;
    }
    if (!targetId) return false;
    const alreadyActive = state.activeLesson?.session_id === targetId;
    if (alreadyActive && latest.session?.connection_stage === "TEACHING_STARTED") return true;
    const bindResp = await fetch(`${API_BASE}/api/v1/cp3/sessions/${targetId}/bind`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        binding_token: targetToken,
        companion_kind: "electron",
      }),
    });
    if (!bindResp.ok) return false;
    const bound = await bindResp.json();
    const ackResp = await fetch(`${API_BASE}/api/v1/cp3/sessions/${targetId}/ack`, {
      method: "POST",
    });
    const acked = ackResp.ok ? await ackResp.json() : bound.session;
    renderLessonBanner(acked, !alreadyActive);
    console.log(
      `[ELECTRON SESSION] session_id=${acked.session_id} curriculum_id=${acked.curriculum_id} lesson_id=${acked.lesson_id} step_id=${acked.current_step_id} stage=${acked.connection_stage}`
    );
    return true;
  } catch (err) {
    console.warn("[ELECTRON SESSION] bind skipped:", err);
    return false;
  }
}

async function sendSessionAction(action) {
  if (!state.activeLesson || !state.sessionId) return;
  try {
    const r = await fetch(`${API_BASE}/api/v1/cp3/sessions/${state.sessionId}/action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action }),
    });
    if (r.ok) {
      const snap = await r.json();
      if (action === "repeat") _lastSpokenStepKey = "";
      if (snap.session_id === state.sessionId) renderLessonBanner(snap, true);
    }
  } catch {
    // Non-fatal UI error
  }
}

// Keep Electron synced with newly started lessons automatically every 2.5s (lightweight GET)
setInterval(async () => {
  if (!API_BASE.startsWith("http://127.0.0.1:")) return;
  try {
    const r = await fetch(`${API_BASE}/api/v1/cp3/sessions/latest`);
    const d = await r.json();
    if (d.active && d.session && d.session.session_id !== state.sessionId) {
      await bindActiveTeachingSession();
    }
  } catch {
    setStatus("Offline", "OFFLINE", "offline");
  }
}, 2500);

// Background OCR warm-up on meaningful pixel change (excludes overlay, tolerates cursor blink)
let _lastWarmLuma = null;
setInterval(async () => {
  if (
    !state.active ||
    state.paused ||
    state.userSpeaking ||
    state.tutorSpeaking ||
    state.askLiveCount > 0 ||
    state.warmInFlight ||
    !state.sourceId
  ) {
    return;
  }
  state.warmInFlight = true;
  const warmSession = state.sessionId;
  const warmGeneration = state.generationId;
  try {
    const jpg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
    if (state.sessionId !== warmSession || state.generationId !== warmGeneration || !jpg?.length) return;
    const curLuma = await decodeDownscaledLuma(jpg);
    if (!curLuma) return;
    const ovRect = window.hunarverseDesktop.getOverlayRect
      ? await window.hunarverseDesktop.getOverlayRect()
      : null;
    const diff = _lastWarmLuma
      ? meanAbsDiffExcludingOverlay(_lastWarmLuma, curLuma, ovRect)
      : 1.0;
    const changed = diff >= FRAME_DIFF_THRESHOLD;
    if (!changed) return;
    console.log(
      `[FRAME DIFF:poll] diff=${diff.toFixed(5)} threshold=${FRAME_DIFF_THRESHOLD} changed=true`
    );
    _lastWarmLuma = curLuma;
    // Always watch while a lesson is active (regardless of NEXT:), wait for typing to settle (1.5s)
    const lessonActive = Boolean(state.activeLesson) && !state.paused;
    const shouldCheck =
      (lessonActive || state.waitAction) &&
      state.waitActionLuma &&
      meanAbsDiffExcludingOverlay(state.waitActionLuma, curLuma, ovRect) >= FRAME_DIFF_THRESHOLD &&
      !state.actionCheckInFlight &&
      !state.userSpeaking;
    if (shouldCheck) {
      if (state.settleTimer) clearTimeout(state.settleTimer);
      const settleGen = state.generationId;
      state.settleTimer = setTimeout(async () => {
        state.settleTimer = null;
        if (
          settleGen !== state.generationId ||
          state.userSpeaking ||
          state.askLiveCount > 0 ||
          state.actionCheckInFlight
        ) {
          return;
        }
        state.waitAction = false;
        state.actionCheckInFlight = true;
        state.waitActionLuma = curLuma;
        setStatus("CHECKING", "VERIFYING ACTION", "");
        try {
          const settledJpg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
          if (!settledJpg || settledJpg.length === 0) return;
          const cfd = new FormData();
          cfd.append("session_id", state.sessionId);
          cfd.append("previous_instruction", state.lastActionInstruction || "");
          cfd.append("language", state.languageCode || "en-IN");
          cfd.append("screenshot", new Blob([settledJpg], { type: "image/jpeg" }), "check.jpg");
          await appendOverlayRect(cfd);
          const cr = await fetch(`${API_BASE}/api/v1/demo/check-action`, {
            method: "POST",
            body: cfd,
          });
          const cd = await cr.json();
          if (settleGen !== state.generationId || state.userSpeaking) return;
          if (cd.ok && cd.silent) {
            // PARTIAL progress: stay quiet, keep watching!
            setStatus("LIVE", "OBSERVING", "");
            return;
          }
          if (cd.ok && cd.answer) {
            if (cd.advanced) {
              state.lastProgressAtMs = Date.now();
              state.hintGivenForStep = "";
              const sr = await fetch(`${API_BASE}/api/v1/cp3/sessions/${state.sessionId}`);
              if (sr.ok) renderLessonBanner(await sr.json(), false);
            }
            playStepQueue(
              cd.steps || [],
              cd.audio_base64,
              cd.audio_mime || "audio/mpeg",
              settleGen
            );
          }
        } catch {
          setStatus("LIVE", "OBSERVING", "");
        } finally {
          state.actionCheckInFlight = false;
        }
      }, 1500);
      return;
    }

    // One-shot idle hint after 25s with no progress on current task, then wait silently
    if (
      lessonActive &&
      state.activeLesson &&
      state.hintGivenForStep !== state.activeLesson.current_step_id &&
      Date.now() - state.lastProgressAtMs >= 25000 &&
      !state.tutorSpeaking &&
      !state.userSpeaking
    ) {
      state.hintGivenForStep = state.activeLesson.current_step_id;
      sendSessionAction("help");
      return;
    }
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("screenshot", new Blob([jpg], { type: "image/jpeg" }), "warm.jpg");
    await appendOverlayRect(fd);
    if (state.sessionId !== warmSession || state.generationId !== warmGeneration) return;
    fd.set("session_id", warmSession);
    await fetch(`${API_BASE}/api/v1/demo/warm-ocr`, { method: "POST", body: fd });
  } catch {
    // Non-fatal background warm-up error
  } finally {
    state.warmInFlight = false;
  }
}, 3000);

if (window.hunarverseDesktop.onSessionRefresh) {
  window.hunarverseDesktop.onSessionRefresh(() => bindActiveTeachingSession());
}

/**
 * Purpose: Handle More options actions contextually for active lessons or freeform Q&A.
 * Inputs: action (string) — "done" | "repeat" | "help".
 * Outputs: Promise<void>.
 * Side Effects: Calls backend lesson action API, replays last reply via /speak, or shows freeform help caption.
 */
async function handleMoreOptionAction(action) {
  const buttonTurnId = crypto.randomUUID();
  flowEvent(buttonTurnId, "trigger", {trigger: "button", action});
  if (state.activeLesson) {
    await sendSessionAction(action);
    return;
  }
  if (action === "repeat" && state.lastTutorReply) {
    const genId = state.generationId;
    const learnerSpeech = learnerSpeechOnly(state.lastTutorReply);
    el("instructionText").textContent = learnerSpeech;
    const media = await prefetchStepAudio(0, learnerSpeech, genId);
    if (media && media.b64 && genId === state.generationId && state.active) {
      playAudio(media.b64, genId, media.mime);
    }
    return;
  }
  if (action === "help") {
    el("instructionText").textContent =
      "Ask any question about what is on your screen, or open Console to start a guided lesson.";
    syncControlStates();
  }
}

el("stepDoneBtn").addEventListener("click", () => handleMoreOptionAction("done"));
el("stepRepeatBtn").addEventListener("click", () => handleMoreOptionAction("repeat"));
el("stepHelpBtn").addEventListener("click", () => handleMoreOptionAction("help"));
el("activeSourceSelect").addEventListener("change", event => {
  state.manualSourceId = event.target.value === "auto" ? null : event.target.value;
  updateCaptureSource().catch(error => console.warn("[SOURCE OVERRIDE ERROR]", error));
});

syncControlStates();
updateLessonHeader();
refreshSources().then(() => bindActiveTeachingSession());
