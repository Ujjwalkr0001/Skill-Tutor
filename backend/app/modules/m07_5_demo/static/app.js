/**
 * HunarVerse AI — Module 7.5 live PowerPoint AI Tutor frontend controller.
 * Uses browser getDisplayMedia() + Canvas + MediaRecorder + real Sarvam APIs.
 */

const state = {
  sessionId: null,
  lesson: null,
  stream: null,
  autoTimer: null,
  inFlight: false,
  isPlayingAudio: false,
  lastFrameHash: null,
  lastAudioBase64: null,
  lastFeedbackSpoken: "",
  mediaRecorder: null,
  audioChunks: [],
  recording: false,
};

const el = (id) => document.getElementById(id);

/** Set a badge text and visual tone class. */
function setBadge(node, text, tone = "neutral") {
  node.textContent = text;
  node.className = `badge ${tone}`;
}

/** Highlight active pipeline stage based on real request lifecycle. */
function highlightPipelineStage(activeStage, doneStages = []) {
  document.querySelectorAll(".pipe-node").forEach((node) => {
    const st = node.dataset.stage;
    node.classList.remove("active", "done");
    if (doneStages.includes(st)) node.classList.add("done");
    if (st === activeStage) node.classList.add("active");
  });
}

/** Render lesson header and step progress dots. */
function renderLesson(lesson, session) {
  if (!lesson) return;
  el("skillTitle").textContent = lesson.skill_name;
  el("moduleTitle").textContent = lesson.module_title;
  el("sourceLabel").textContent = lesson.source_label.split(" ")[0];

  const idx = session ? session.current_step_index : 0;
  const step = lesson.steps[idx] || lesson.steps[0];
  el("stepCounter").textContent = `Step ${idx + 1} of ${lesson.steps.length}`;
  el("stepTitle").textContent = step.title;
  el("expectedText").textContent = step.expected_state.state_name;

  const dots = el("stepDots");
  dots.innerHTML = "";
  lesson.steps.forEach((s, i) => {
    const d = document.createElement("span");
    d.className = "step-dot";
    if (session && session.completed_step_ids.includes(s.step_id)) d.classList.add("done");
    else if (i === idx) d.classList.add("active");
    dots.appendChild(d);
  });
}

/** Update the Sarvam AI Live Activity card from actual backend response records. */
function updateSarvamActivityPanel(activities = []) {
  const map = {
    "Saaras STT": "act-saaras",
    "Sarvam LLM": "act-llm",
    "Bulbul TTS": "act-bulbul",
    "Ribbon OCR": "act-ocr",
  };
  for (const act of activities) {
    const cardId = map[act.product_name];
    if (!cardId) continue;
    const card = el(cardId);
    if (!card) continue;
    const badge = card.querySelector(".badge");
    const detail = card.querySelector(".act-detail");
    const tone =
      act.status === "COMPLETED" ? "ok" :
      act.status === "PROCESSING" || act.status === "PLAYING" ? "run" :
      act.status === "FAILED" ? "bad" :
      act.status === "UNAVAILABLE" ? "warn" : "neutral";
    const latencyLabel = act.latency_ms != null ? ` (${Math.round(act.latency_ms)} ms)` : "";
    setBadge(badge, `${act.status}${latencyLabel}`, tone);
    detail.textContent = act.output_preview || act.operation;
  }
}

/** Play real Sarvam Bulbul WAV audio and sync equalizer indicator. */
async function playTutorAudio(base64Wav) {
  if (!base64Wav) return;
  state.lastAudioBase64 = base64Wav;
  const audio = el("tutorAudio");
  const indicator = el("audioIndicator");
  const statusEl = el("audioStatus");

  audio.pause();
  audio.src = `data:audio/wav;base64,${base64Wav}`;
  state.isPlayingAudio = true;
  indicator.classList.add("playing");
  statusEl.textContent = "Playing Bulbul TTS...";
  highlightPipelineStage("audio", ["capture", "ocr", "llm", "tts"]);

  return new Promise((resolve) => {
    const finish = () => {
      state.isPlayingAudio = false;
      indicator.classList.remove("playing");
      statusEl.textContent = "Audio Ready";
      highlightPipelineStage(null, ["capture", "ocr", "llm", "tts", "audio"]);
      resolve();
    };
    audio.onended = finish;
    audio.onerror = () => {
      statusEl.textContent = "Playback Blocked";
      finish();
    };
    audio.play().catch(() => {
      statusEl.textContent = "Click Repeat to Play";
      finish();
    });
  });
}

/** Replay cached Bulbul WAV audio without calling the API again. */
async function repeatExplanation() {
  if (state.lastAudioBase64) {
    await playTutorAudio(state.lastAudioBase64);
  }
}

/** Capture current video frame into JPEG Blob + lightweight change fingerprint. */
async function captureCurrentFrame() {
  const video = el("screenVideo");
  if (!video.srcObject || video.videoWidth === 0 || video.videoHeight === 0) return null;

  const canvas = el("captureCanvas");
  const maxW = 1440;
  const scale = video.videoWidth > maxW ? maxW / video.videoWidth : 1;
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

  // Sample lightweight top-ribbon pixel signature to skip unchanged frames
  const strip = ctx.getImageData(0, 0, canvas.width, Math.max(40, Math.round(canvas.height * 0.25))).data;
  let sum = 0;
  for (let i = 0; i < strip.length; i += 400) {
    sum = (sum + strip[i] + strip[i + 1] + strip[i + 2]) % 100000007;
  }
  const hash = `${canvas.width}x${canvas.height}:${sum}`;

  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  return { blob, hash };
}

/** Send captured screenshot to backend for dynamic OCR + verification + Sarvam feedback. */
async function submitObservation(force = false) {
  if (state.inFlight || (!force && state.isPlayingAudio)) return;
  const frame = await captureCurrentFrame();
  if (!frame || !frame.blob) return;
  if (!force && frame.hash === state.lastFrameHash) return;

  state.inFlight = true;
  state.lastFrameHash = frame.hash;
  highlightPipelineStage("ocr", ["capture"]);
  setBadge(el("sessionBadge"), "Analyzing Screen", "run");

  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", el("languageSelect").value);
    fd.append("synthesize_audio", "true");
    fd.append("screenshot", frame.blob, "screen.jpg");

    const resp = await fetch("/api/v1/demo/observe", { method: "POST", body: fd });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();

    highlightPipelineStage("tts", ["capture", "ocr", "llm"]);
    renderLesson(state.lesson, data.session);

    el("observedText").textContent = data.observed_state.current_application_state;
    const v = data.verification.verdict;
    const vTone = v === "CORRECT" ? "ok" : v === "INCORRECT" ? "bad" : "warn";
    setBadge(el("verdictBadge"), v, vTone);
    el("obsMeta").textContent =
      `OCR: ${data.observed_state.ocr_latency_ms} ms | ` +
      `Evidence: ${(data.observed_state.supporting_evidence || []).join(", ") || "none"}`;
    el("totalLatency").textContent = `${Math.round(data.total_latency_ms)} ms`;

    el("feedbackText").textContent = data.feedback.spoken_feedback;
    updateSarvamActivityPanel(data.activities);
    setBadge(el("sessionBadge"), "Live Tutoring", "ok");

    // Avoid repeating identical spoken correction back-to-back during auto-observe
    const speakNow = force || data.feedback.spoken_feedback !== state.lastFeedbackSpoken;
    state.lastFeedbackSpoken = data.feedback.spoken_feedback;
    if (speakNow && data.audio_base64) {
      await playTutorAudio(data.audio_base64);
    } else {
      highlightPipelineStage(null, ["capture", "ocr", "llm"]);
    }
  } catch (err) {
    el("obsMeta").textContent = `Observation error: ${err.message}`;
    setBadge(el("sessionBadge"), "Error", "bad");
  } finally {
    state.inFlight = false;
  }
}

/** Start browser screen sharing via getDisplayMedia() and optional auto-observation. */
async function startScreenCapture() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
    alert("Screen sharing is not supported in this browser.");
    return;
  }
  try {
    state.stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
    const video = el("screenVideo");
    video.srcObject = state.stream;
    el("videoPlaceholder").classList.add("hidden");
    setBadge(el("captureStatus"), "Sharing Live", "ok");
    highlightPipelineStage("capture");

    state.stream.getVideoTracks()[0].onended = stopScreenCapture;

    if (state.autoTimer) clearInterval(state.autoTimer);
    state.autoTimer = setInterval(() => {
      if (el("autoObserveToggle").checked) submitObservation(false);
    }, 2500);
    setTimeout(() => submitObservation(true), 800);
  } catch (err) {
    setBadge(el("captureStatus"), "Permission Denied", "warn");
  }
}

/** Stop screen sharing and clear periodic observation timer. */
function stopScreenCapture() {
  if (state.autoTimer) {
    clearInterval(state.autoTimer);
    state.autoTimer = null;
  }
  if (state.stream) {
    state.stream.getTracks().forEach((t) => t.stop());
    state.stream = null;
  }
  el("screenVideo").srcObject = null;
  el("videoPlaceholder").classList.remove("hidden");
  setBadge(el("captureStatus"), "Stopped", "neutral");
}

/** Toggle push-to-talk recording -> Sarvam Saaras v4 STT -> Sarvam LLM -> Bulbul TTS. */
async function toggleMicrophoneRecording() {
  const btn = el("askBtn");
  if (state.recording && state.mediaRecorder) {
    state.mediaRecorder.stop();
    state.recording = false;
    btn.classList.remove("recording");
    btn.textContent = "Ask Tutor (Mic)";
    return;
  }

  try {
    const micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioChunks = [];
    state.mediaRecorder = new MediaRecorder(micStream);
    state.mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) state.audioChunks.push(e.data);
    };
    state.mediaRecorder.onstop = async () => {
      micStream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(state.audioChunks, { type: "audio/webm" });
      await submitLearnerAudio(blob);
    };
    state.mediaRecorder.start();
    state.recording = true;
    btn.classList.add("recording");
    btn.textContent = "Stop & Send";
  } catch (err) {
    el("transcriptText").textContent = "Microphone permission denied.";
  }
}

/** Upload recorded voice question to Sarvam Saaras STT, then ask Sarvam LLM + Bulbul TTS. */
async function submitLearnerAudio(blob) {
  el("transcriptText").textContent = "Transcribing with Sarvam Saaras...";
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", el("languageSelect").value);
    fd.append("audio", blob, "question.webm");

    const sttResp = await fetch("/api/v1/demo/transcribe", { method: "POST", body: fd });
    if (!sttResp.ok) throw new Error(`STT HTTP ${sttResp.status}`);
    const sttData = await sttResp.json();
    el("transcriptText").textContent = sttData.transcript || "(No speech detected)";
    updateSarvamActivityPanel([sttData.activity]);

    if (!sttData.transcript) return;
    const askResp = await fetch("/api/v1/demo/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: state.sessionId,
        question: sttData.transcript,
        language: el("languageSelect").value,
        synthesize_audio: true,
      }),
    });
    if (!askResp.ok) throw new Error(`Ask HTTP ${askResp.status}`);
    const askData = await askResp.json();
    el("feedbackText").textContent = askData.answer;
    updateSarvamActivityPanel(askData.activities);
    if (askData.audio_base64) await playTutorAudio(askData.audio_base64);
  } catch (err) {
    el("transcriptText").textContent = `Voice error: ${err.message}`;
  }
}

/** Reset session back to step 1 and clear cached observation. */
async function resetDemo() {
  state.lastFrameHash = null;
  state.lastFeedbackSpoken = "";
  const resp = await fetch(`/api/v1/demo/reset?session_id=${encodeURIComponent(state.sessionId)}`, {
    method: "POST",
  });
  const session = await resp.json();
  renderLesson(state.lesson, session);
  el("observedText").textContent = "Waiting for screen...";
  setBadge(el("verdictBadge"), "WAITING", "neutral");
  el("feedbackText").textContent = "Demo reset. Share PowerPoint and open a tab to begin.";
}

/** Bootstrap lesson metadata, create session, and check real Sarvam readiness. */
async function init() {
  const [lessonResp, sessResp, healthResp] = await Promise.all([
    fetch("/api/v1/demo/lesson"),
    fetch("/api/v1/demo/session/start?language=hi-IN", { method: "POST" }),
    fetch("/api/v1/demo/health"),
  ]);
  state.lesson = await lessonResp.json();
  const session = await sessResp.json();
  const health = await healthResp.json();
  state.sessionId = session.session_id;
  renderLesson(state.lesson, session);
  setBadge(
    el("sessionBadge"),
    health.sarvam_configured ? "Sarvam Ready" : "Sarvam Not Configured",
    health.sarvam_configured ? "ok" : "warn"
  );

  el("shareBtn").addEventListener("click", startScreenCapture);
  el("checkBtn").addEventListener("click", () => submitObservation(true));
  el("askBtn").addEventListener("click", toggleMicrophoneRecording);
  el("repeatBtn").addEventListener("click", repeatExplanation);
  el("stopBtn").addEventListener("click", stopScreenCapture);
  el("resetBtn").addEventListener("click", resetDemo);
}

init();
