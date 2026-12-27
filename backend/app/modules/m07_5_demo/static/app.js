/**
 * HunarVerse AI — Hands-Free Live AI Video Call Controller (Module 7.7).
 * Automatically runs continuous visual observation (/api/v1/rt/live-tick),
 * Web Audio API Voice Activity Detection (VAD), barge-in interruption,
 * Sarvam Saaras v4 STT, Sarvam 105B LLM, and Sarvam Bulbul v3 TTS.
 */

const state = {
  sessionId: null,
  language: "hi-IN",
  active: false,
  paused: false,
  micMuted: false,
  videoStream: null,
  micStream: null,
  mode: "screen",
  obsTimer: null,
  obsInFlight: false,
  tutorSpeaking: false,
  audioCtx: null,
  analyser: null,
  vadRaf: null,
  mediaRecorder: null,
  speechChunks: [],
  userSpeaking: false,
  silenceStartMs: 0,
  generationId: 0,
};

const el = (id) => document.getElementById(id);

/** Update reactive call status pill, avatar ring, and label from real events. */
function setCallStatus(statusText, labelText, tone = "run", avatarMode = "") {
  const pill = el("callStatusPill");
  pill.textContent = statusText;
  pill.className = `pill ${tone}`;
  el("stateLabel").textContent = labelText;
  const wrap = el("avatarWrap");
  wrap.className = `avatar-wrap ${avatarMode}`;
}

/** Update live equalizer bars using actual mic/audio RMS energy [0..1]. */
function renderWaveform(level, color = "#38bdf8") {
  const bars = el("waveform").querySelectorAll("span");
  bars.forEach((bar, i) => {
    const scale = 0.45 + Math.abs(Math.sin(performance.now() / 120 + i));
    const h = Math.max(5, Math.min(28, Math.round(5 + level * 26 * scale)));
    bar.style.height = `${h}px`;
    bar.style.background = level > 0.04 ? color : "#334155";
  });
}

/** Interrupt any active tutor speech immediately (barge-in). */
function interruptTutorSpeech() {
  state.generationId += 1;
  const audio = el("tutorAudio");
  if (!audio.paused) {
    audio.pause();
    audio.currentTime = 0;
  }
  if (state.tutorSpeaking) {
    state.tutorSpeaking = false;
    setCallStatus("INTERRUPTED", "Listening to you...", "warn", "listening");
  }
}

/** Play real Sarvam Bulbul v3 WAV audio with generation guard. */
async function playTutorAudio(base64Wav, genId) {
  if (!base64Wav || genId !== state.generationId || !state.active) return;
  const audio = el("tutorAudio");
  audio.pause();
  audio.src = `data:audio/wav;base64,${base64Wav}`;
  state.tutorSpeaking = true;
  setCallStatus("TUTOR SPEAKING", "Speaking...", "ok", "speaking");

  return new Promise((resolve) => {
    const done = () => {
      state.tutorSpeaking = false;
      if (state.active && !state.paused) {
        setCallStatus("WATCHING & LISTENING", "Waiting for your action...", "run", "");
      }
      resolve();
    };
    audio.onended = done;
    audio.onerror = done;
    audio.play().catch(done);
  });
}

/** Start screen sharing or camera stream based on chosen mode. */
async function startVisualStream(mode) {
  stopVisualStream();
  state.mode = mode;
  if (mode === "screen") {
    state.videoStream = await navigator.mediaDevices.getDisplayMedia({
      video: true,
      audio: false,
    });
  } else {
    state.videoStream = await navigator.mediaDevices.getUserMedia({
      video: true,
      audio: false,
    });
  }
  el("liveVideo").srcObject = state.videoStream;
  el("videoHint").classList.add("hidden");
  el("shareIndicator").textContent = mode === "screen" ? "SCREEN LIVE" : "CAMERA LIVE";
  el("shareIndicator").className = "pill ok";
  el("toggleShareBtn").textContent = "Stop Share";
  state.videoStream.getVideoTracks()[0].onended = stopVisualStream;
}

/** Stop active screen/camera video stream. */
function stopVisualStream() {
  if (state.videoStream) {
    state.videoStream.getTracks().forEach((t) => t.stop());
    state.videoStream = null;
  }
  el("liveVideo").srcObject = null;
  el("videoHint").classList.remove("hidden");
  el("shareIndicator").textContent = "NO SHARE";
  el("shareIndicator").className = "pill neutral";
  el("toggleShareBtn").textContent = "Share Screen";
}

/** Capture current video frame into JPEG Blob and send to Module 7.7 /live-tick. */
async function runLiveObservationTick(force = false) {
  if (!state.active || state.paused || state.obsInFlight || !state.videoStream) return;
  const video = el("liveVideo");
  if (video.videoWidth === 0 || video.videoHeight === 0) return;

  const canvas = el("captureCanvas");
  const maxW = 1280;
  const scale = video.videoWidth > maxW ? maxW / video.videoWidth : 1;
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);

  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.8));
  if (!blob) return;

  state.obsInFlight = true;
  const tickGen = state.generationId;
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", state.language);
    fd.append("force", String(force));
    fd.append("screenshot", blob, "frame.jpg");

    const resp = await fetch("/api/v1/rt/live-tick", { method: "POST", body: fd });
    if (!resp.ok) return;
    const data = await resp.json();

    if (data.skipped) {
      el("diagMeta").textContent = `Skipped unchanged frame (diff=${data.mad}, ${data.change_detect_ms}ms)`;
      return;
    }

    if (data.current_step) {
      el("lessonBanner").textContent = `${data.current_step.title} — ${data.current_step.instruction}`;
    }
    el("diagMeta").textContent =
      `Tab: ${data.observed_state?.active_ui_tab} | OCR: ${data.ocr_ms}ms | ` +
      `LLM: ${data.llm_ms}ms | TTS: ${data.tts_ms ?? "--"}ms | Policy: ${data.intervention?.intervention_type}`;

    if (data.should_speak && tickGen === state.generationId) {
      el("captionBox").textContent = data.caption;
      el("chipLlm").textContent = data.llm_model || "Sarvam 105B";
      el("chipBulbul").textContent = data.tts_ms ? `Bulbul ${Math.round(data.tts_ms)}ms` : "Bulbul v3";
      if (data.audio_base64) await playTutorAudio(data.audio_base64, tickGen);
    }
  } finally {
    state.obsInFlight = false;
  }
}

/** Start continuous hands-free microphone listening with real Web Audio API VAD. */
async function startMicrophoneVAD() {
  state.micStream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  el("micIndicator").textContent = "MIC LIVE";
  el("micIndicator").className = "pill ok";

  state.audioCtx = new AudioContext();
  const src = state.audioCtx.createMediaStreamSource(state.micStream);
  state.analyser = state.audioCtx.createAnalyser();
  state.analyser.fftSize = 512;
  src.connect(state.analyser);

  const buf = new Uint8Array(state.analyser.fftSize);
  const VAD_START = 0.085;
  const SILENCE_MS = 1050;

  const loop = () => {
    if (!state.active) return;
    state.analyser.getByteTimeDomainData(buf);
    let sumSq = 0;
    for (let i = 0; i < buf.length; i++) {
      const v = (buf[i] - 128) / 128;
      sumSq += v * v;
    }
    const rms = Math.sqrt(sumSq / buf.length);

    if (state.tutorSpeaking) {
      renderWaveform(0.38, "#22c55e");
    } else if (!state.micMuted && !state.paused) {
      renderWaveform(rms * 3.0, "#38bdf8");
    } else {
      renderWaveform(0, "#334155");
    }

    if (!state.micMuted && !state.paused) {
      const now = performance.now();
      if (rms >= VAD_START) {
        state.silenceStartMs = 0;
        if (!state.userSpeaking) {
          interruptTutorSpeech();
          beginUtteranceRecording();
        }
      } else if (state.userSpeaking) {
        if (!state.silenceStartMs) state.silenceStartMs = now;
        else if (now - state.silenceStartMs >= SILENCE_MS) {
          finishUtteranceRecording();
        }
      }
    }
    state.vadRaf = requestAnimationFrame(loop);
  };
  state.vadRaf = requestAnimationFrame(loop);
}

/** Begin recording detected learner utterance automatically. */
function beginUtteranceRecording() {
  if (!state.micStream) return;
  state.speechChunks = [];
  state.userSpeaking = true;
  setCallStatus("LEARNER SPEAKING", "Listening to your question...", "run", "listening");
  state.mediaRecorder = new MediaRecorder(state.micStream);
  state.mediaRecorder.ondataavailable = (e) => {
    if (e.data.size > 0) state.speechChunks.push(e.data);
  };
  state.mediaRecorder.onstop = async () => {
    const blob = new Blob(state.speechChunks, { type: "audio/webm" });
    if (blob.size > 800) await handleVoiceUtterance(blob);
  };
  state.mediaRecorder.start();
}

/** Finalize learner utterance after VAD detects end of speech. */
function finishUtteranceRecording() {
  state.userSpeaking = false;
  state.silenceStartMs = 0;
  if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
    state.mediaRecorder.stop();
  }
}

/** Send detected utterance to Sarvam Saaras v4 -> Sarvam LLM -> Bulbul v3 TTS. */
async function handleVoiceUtterance(blob) {
  const genId = state.generationId;
  setCallStatus("TUTOR THINKING", "Understanding your question...", "run", "");
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", state.language);
    fd.append("audio", blob, "utterance.webm");

    const sttResp = await fetch("/api/v1/demo/transcribe", { method: "POST", body: fd });
    if (!sttResp.ok) return;
    const stt = await sttResp.json();
    el("chipSaaras").textContent = `Saaras ${Math.round(stt.latency_ms)}ms`;
    if (!stt.transcript || genId !== state.generationId) {
      setCallStatus("WATCHING & LISTENING", "Waiting for your action...", "run", "");
      return;
    }

    el("captionBox").textContent = `You: "${stt.transcript}"`;
    const askResp = await fetch("/api/v1/demo/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: state.sessionId,
        question: stt.transcript,
        language: state.language,
        synthesize_audio: true,
      }),
    });
    if (!askResp.ok || genId !== state.generationId) return;
    const ans = await askResp.json();
    el("captionBox").textContent = ans.answer;
    el("chipLlm").textContent = `LLM ${Math.round(ans.reasoning_latency_ms)}ms`;
    el("chipBulbul").textContent = `Bulbul ${Math.round(ans.tts_latency_ms || 0)}ms`;
    if (ans.audio_base64) await playTutorAudio(ans.audio_base64, genId);
  } catch {
    setCallStatus("RECONNECTING", "Connection issue, still watching...", "warn", "");
  }
}

/** Single-click Start Live Session: starts screen/camera, VAD mic, and proactive loop. */
async function startLiveSession() {
  state.language = el("languageSelect").value;
  const mode = el("modeSelect").value;

  const sessResp = await fetch(`/api/v1/demo/session/start?language=${encodeURIComponent(state.language)}`, {
    method: "POST",
  });
  const session = await sessResp.json();
  state.sessionId = session.session_id;
  state.active = true;
  state.paused = false;

  el("setupView").classList.add("hidden");
  el("callView").classList.remove("hidden");
  setCallStatus("CONNECTING", "Starting visual & voice streams...", "run", "");

  try {
    await startVisualStream(mode);
  } catch {
    el("captionBox").textContent = "Visual permission skipped — voice tutoring is still live.";
  }
  try {
    await startMicrophoneVAD();
  } catch {
    el("micIndicator").textContent = "MIC BLOCKED";
    el("micIndicator").className = "pill warn";
  }

  setCallStatus("WATCHING & LISTENING", "Watching & listening hands-free", "ok", "");
  state.obsTimer = setInterval(() => runLiveObservationTick(false), 2000);
  setTimeout(() => runLiveObservationTick(true), 800);
}

/** Cleanly release all media, audio, and timer resources on End Call. */
function endLiveSession() {
  state.active = false;
  interruptTutorSpeech();
  if (state.obsTimer) clearInterval(state.obsTimer);
  if (state.vadRaf) cancelAnimationFrame(state.vadRaf);
  stopVisualStream();
  if (state.micStream) {
    state.micStream.getTracks().forEach((t) => t.stop());
    state.micStream = null;
  }
  if (state.audioCtx) {
    state.audioCtx.close().catch(() => {});
    state.audioCtx = null;
  }
  setCallStatus("SESSION ENDED", "Call ended", "neutral", "");
  el("callView").classList.add("hidden");
  el("setupView").classList.remove("hidden");
}

el("startCallBtn").addEventListener("click", startLiveSession);
el("muteMicBtn").addEventListener("click", () => {
  state.micMuted = !state.micMuted;
  el("muteMicBtn").textContent = state.micMuted ? "Unmute Mic" : "Mute Mic";
  el("muteMicBtn").classList.toggle("muted", state.micMuted);
  el("micIndicator").textContent = state.micMuted ? "MIC MUTED" : "MIC LIVE";
  el("micIndicator").className = state.micMuted ? "pill warn" : "pill ok";
});
el("toggleCamBtn").addEventListener("click", () => startVisualStream("camera"));
el("toggleShareBtn").addEventListener("click", () => {
  if (state.videoStream) stopVisualStream();
  else startVisualStream("screen");
});
el("pauseBtn").addEventListener("click", () => {
  state.paused = !state.paused;
  el("pauseBtn").textContent = state.paused ? "Resume" : "Pause";
  setCallStatus(
    state.paused ? "PAUSED" : "WATCHING & LISTENING",
    state.paused ? "Tutor paused" : "Watching & listening hands-free",
    state.paused ? "warn" : "ok",
    ""
  );
});
el("endCallBtn").addEventListener("click", endLiveSession);
el("diagCheckBtn").addEventListener("click", () => runLiveObservationTick(true));
