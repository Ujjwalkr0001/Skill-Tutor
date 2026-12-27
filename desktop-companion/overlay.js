/**
 * HunarVerse AI — Hands-Free Floating Desktop Call Companion (Module 7.7).
 * Single button Start Live Session -> automatic on-demand desktopCapturer
 * observation + continuous Web Audio VAD + barge-in + proactive Sarvam voice.
 */

const API_BASE = "http://127.0.0.1:8000";

const state = {
  sessionId: "desktop_live_call",
  languageCode: "en-IN",
  activeLesson: null,
  lastStateVersion: 0,
  expanded: true,
  active: false,
  paused: false,
  muted: false,
  obsInFlight: false,
  obsTimer: null,
  sourceId: null,
  micStream: null,
  audioCtx: null,
  analyser: null,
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
};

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

function setStatus(pillText, tagText, dotMode = "") {
  el("statusPill").textContent = pillText;
  el("liveTag").textContent = tagText;
  el("avatarDot").className = `avatar-dot ${dotMode}`;
}

function renderWave(level, color = "#38bdf8") {
  el("waveform").querySelectorAll("span").forEach((bar, i) => {
    const h = Math.max(4, Math.min(20, Math.round(4 + level * 18 * (0.5 + Math.abs(Math.sin(performance.now() / 110 + i))))));
    bar.style.height = `${h}px`;
    bar.style.background = level > 0.04 ? color : "#334155";
  });
}

function interruptSpeech(reason = "unknown") {
  const prev = state.generationId;
  state.generationId += 1;
  console.log(`[GEN_ID] ${prev} -> ${state.generationId} reason=${reason}`);
  state.stepQueue = [];
  state.prefetchedAudio = {};
  state.waitAction = false;
  const audio = el("tutorAudio");
  audio.pause();
  audio.currentTime = 0;
  if (state.tutorSpeaking) {
    state.tutorSpeaking = false;
    setStatus("INTERRUPTED", "LISTENING", "listening");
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

function playAudio(b64, genId, mime = "audio/mpeg") {
  if (!b64 || state.muted || genId !== state.generationId) {
    console.warn(
      `[AUDIO DROP] resp_genId=${genId} cur_genId=${state.generationId} ` +
      `reason=${!b64 ? "empty_audio" : state.muted ? "muted" : "stale_gen_id"}`
    );
    return;
  }
  const audio = el("tutorAudio");
  audio.pause();
  setAudioSourceFromBase64(audio, b64, mime);
  audio.volume = 1.0;
  audio.muted = false;
  state.tutorSpeaking = true;
  setStatus("SPEAKING", "TUTOR SPEAKING", "speaking");
  console.log(`[AUDIO PLAY] genId=${genId} mime=${mime} b64_len=${b64.length}`);
  audio.onended = () => {
    state.tutorSpeaking = false;
    if (state.active && !state.paused) setStatus("LIVE", "OBSERVING", "");
  };
  audio.play().catch((err) => {
    console.error(`[AUDIO PLAY ERROR] genId=${genId} mime=${mime}`, err);
    state.tutorSpeaking = false;
  });
}

async function refreshSources() {
  const sources = await window.hunarverseDesktop.listCaptureSources();
  const sel = el("sourceSelect");
  sel.innerHTML = "";
  for (const s of sources) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = s.name;
    // Prefer Entire Screen so switching apps is genuinely observed in real time!
    if (s.name.toLowerCase().includes("entire screen") || s.name.toLowerCase().startsWith("screen ")) {
      opt.selected = true;
    }
    sel.appendChild(opt);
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
      el("instructionText").textContent = data.caption;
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
    renderWave(state.tutorSpeaking ? 0.45 : state.muted ? 0 : rms * 3.2, state.tutorSpeaking ? "#22c55e" : "#38bdf8");

    if (!state.muted && !state.paused) {
      const now = performance.now();
      if (rms >= 0.085) {
        state.silenceStartMs = 0;
        if (!state.userSpeaking) {
          interruptSpeech("vad_barge_in");
          state.chunks = [];
          state.userSpeaking = true;
          state.speechStartFrame = null;
          setStatus("LISTENING", "LEARNER SPEAKING", "listening");
          // 350ms continuous speech debounce -> PREFETCH screen via Gemma 4 WHILE user speaks!
          if (state.prefetchTimer) clearTimeout(state.prefetchTimer);
          if (state.sourceId) {
            state.prefetchTimer = setTimeout(() => {
              if (!state.userSpeaking || !state.sourceId) return;
              window.hunarverseDesktop.captureSourceFrame(state.sourceId).then((jpg) => {
                if (jpg && jpg.length > 0) {
                  state.speechStartFrame = jpg;
                  const pfd = new FormData();
                  pfd.append("session_id", state.sessionId);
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
          state.mediaRecorder.onstop = async () => {
            const blob = new Blob(state.chunks, { type: "audio/webm" });
            const endFrame = state.sourceId
              ? await window.hunarverseDesktop.captureSourceFrame(state.sourceId)
              : null;
            if (blob.size > 800) await handleQuestion(blob, state.speechStartFrame, endFrame);
          };
          state.mediaRecorder.start();
        }
      } else if (state.userSpeaking) {
        if (!state.silenceStartMs) state.silenceStartMs = now;
        else if (now - state.silenceStartMs >= 1000) {
          state.userSpeaking = false;
          state.silenceStartMs = 0;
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
  } catch {
    // Non-fatal fallback
  }
}

function showStepAnnotations(anns) {
  if (!window.hunarverseDesktop.updateAnnotations) return;
  if (state.annClearTimer) clearTimeout(state.annClearTimer);
  if (Array.isArray(anns) && anns.length > 0) {
    window.hunarverseDesktop.updateAnnotations(anns);
    state.annClearTimer = setTimeout(() => {
      state.annClearTimer = null;
      window.hunarverseDesktop.clearAnnotations();
    }, 9000);
  } else if (window.hunarverseDesktop.clearAnnotations) {
    window.hunarverseDesktop.clearAnnotations();
  }
}

async function prefetchStepAudio(stepIdx, sayText, genId) {
  if (!sayText || state.muted || genId !== state.generationId) return null;
  try {
    const resp = await fetch(`${API_BASE}/api/v1/demo/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: state.sessionId,
        text: sayText,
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

function playStepQueue(steps, firstAudioB64, firstMime, genId) {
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
    el("instructionText").textContent = step.say || "";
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
    if (!media && !state.muted) {
      media = await prefetchStepAudio(idx, step.say, genId);
    }
    if (genId !== state.generationId) return;

    const finishStep = () => {
      if (genId !== state.generationId) return;
      state.tutorSpeaking = false;
      if (hasNext) {
        playIdx(idx + 1);
      } else if (step.next_mode === "WAIT_ACTION") {
        state.stepQueue = [];
        state.waitAction = true;
        state.lastActionInstruction = step.say || "";
        state.waitActionLuma = state.queueFrameLuma || _lastWarmLuma;
        setStatus("WAIT", "WAITING FOR ACTION", "");
      } else {
        state.stepQueue = [];
        setStatus("LIVE", "LISTENING", "listening");
      }
    };

    if (!media || !media.b64 || state.muted) {
      setTimeout(finishStep, 1200);
      return;
    }
    const audio = el("tutorAudio");
    audio.pause();
    setAudioSourceFromBase64(audio, media.b64, media.mime);
    audio.volume = 1.0;
    audio.muted = false;
    state.tutorSpeaking = true;
    setStatus("SPEAKING", `STEP ${idx + 1}/${state.stepQueue.length}`, "speaking");
    console.log(
      `[AUDIO PLAY:step] idx=${idx} genId=${genId} mime=${media.mime} b64_len=${media.b64.length}`
    );
    audio.onended = finishStep;
    audio.play().catch((err) => {
      console.error(`[AUDIO PLAY ERROR:step] idx=${idx} genId=${genId} mime=${media.mime}`, err);
      finishStep();
    });
  };

  playIdx(0);
}

async function handleQuestion(blob, startFrame, endFrame) {
  const genId = state.generationId;
  setStatus("THINKING", "UNDERSTANDING", "");
  try {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("language", state.languageCode || "en-IN");
    fd.append("audio", blob, "q.webm");
    await appendOverlayRect(fd);
    if (startFrame && startFrame.length > 0) {
      fd.append("frame_start", new Blob([startFrame], { type: "image/jpeg" }), "start.jpg");
    }
    if (endFrame && endFrame.length > 0) {
      fd.append("frame_end", new Blob([endFrame], { type: "image/jpeg" }), "end.jpg");
    }
    // Single parallel round-trip: Saaras STT + RapidOCR run concurrently!
    const res = await (
      await fetch(`${API_BASE}/api/v1/demo/ask-live`, { method: "POST", body: fd })
    ).json();
    console.log(
      `[ASK-LIVE RECV] resp_genId=${genId} cur_genId=${state.generationId} ` +
      `mime=${res.audio_mime_type || res.audio_mime || "missing"} ` +
      `b64_len=${(res.audio_base64 || "").length}`
    );
    if (!res.transcript || genId !== state.generationId) {
      console.warn(
        `[AUDIO DROP] resp_genId=${genId} cur_genId=${state.generationId} ` +
        `reason=${!res.transcript ? "empty_transcript" : "stale_gen_id"}`
      );
      setStatus("LIVE", "OBSERVING", "");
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
      // Language switched: discard any old-language prefetched audio immediately!
      state.prefetchedAudio = {};
      state.languageCode = res.language_code;
      console.log(`[LANG SYNC] overlay switched to ${res.language_code} (old audio discarded)`);
    } else if (res.language_code) {
      state.languageCode = res.language_code;
    }
    if (Array.isArray(res.steps) && res.steps.length > 0) {
      playStepQueue(res.steps, res.audio_base64, res.audio_mime || "audio/mpeg", genId);
    } else {
      el("instructionText").textContent = res.answer;
      showStepAnnotations(res.annotations || []);
      if (res.audio_base64) playAudio(res.audio_base64, genId, res.audio_mime || "audio/wav");
    }
  } catch (err) {
    console.error("[HANDLE QUESTION ERROR]", err);
    setStatus("LIVE", "OBSERVING", "");
  }
}

async function startLiveCall() {
  state.sourceId = el("sourceSelect").value;
  state.active = true;
  state.paused = false;
  el("setupPane").classList.add("hidden");
  el("activePane").classList.remove("hidden");
  setStatus("LIVE", "OBSERVING", "");

  try {
    await startMicVAD();
  } catch {
    el("instructionText").textContent = "Mic permission denied; screen observation is still live.";
  }
  // Background RapidOCR live-tick polling disabled — Gemma 4 speech-start prefetch is active!
  state.obsTimer = null;
}

function endLiveCall() {
  state.active = false;
  interruptSpeech("end_call");
  if (state.obsTimer) clearInterval(state.obsTimer);
  if (state.vadRaf) cancelAnimationFrame(state.vadRaf);
  if (state.micStream) state.micStream.getTracks().forEach((t) => t.stop());
  if (state.audioCtx) state.audioCtx.close().catch(() => {});
  el("activePane").classList.add("hidden");
  el("setupPane").classList.remove("hidden");
  setStatus("ENDED", "READY", "");
}

function toggleMute() {
  state.muted = !state.muted;
  el("muteBtn").textContent = state.muted ? "Unmute" : "Mute";
  el("muteBtn").classList.toggle("muted", state.muted);
  if (state.muted) interruptSpeech("mute");
}

window.hunarverseDesktop.onShortcutMute(toggleMute);
window.hunarverseDesktop.onShortcutPTT(() => {
  if (state.active) interruptSpeech("ptt");
  else startLiveCall();
});

el("startLiveBtn").addEventListener("click", startLiveCall);
el("muteBtn").addEventListener("click", toggleMute);
el("pauseBtn").addEventListener("click", () => {
  state.paused = !state.paused;
  el("pauseBtn").textContent = state.paused ? "Resume" : "Pause";
  setStatus(state.paused ? "PAUSED" : "LIVE", state.paused ? "PAUSED" : "OBSERVING", "");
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
  if (!sess || !state.sourceId || !window.hunarverseDesktop.updateAnnotations) return;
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
      window.hunarverseDesktop.updateAnnotations(data.annotations);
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
  if (!sess || !sess.current_instruction || state.muted) return;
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
    state.languageCode = langCode;
    const resp = await fetch(`${API_BASE}/api/v1/demo/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sess.session_id,
        text: sess.current_instruction,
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
  const banner = el("lessonBanner");
  if (banner) {
    banner.style.display = "block";
    el("lessonMeta").textContent = `${sess.target_skill} • M${sess.module_index}: ${sess.lesson_title}`;
    el("lessonStepMeta").textContent = `Step ${sess.current_step_index}/${sess.total_steps} • ${sess.teaching_state} • ${sess.connection_stage}`;
  }
  if (sess.current_instruction) {
    el("instructionText").textContent = sess.current_instruction;
  }
  if (autoSpeak) {
    speakStepInstruction(sess);
  }
}

async function bindActiveTeachingSession() {
  try {
    let binding = { sessionId: null, bindingToken: null };
    if (window.hunarverseDesktop.getLaunchBinding) {
      binding = await window.hunarverseDesktop.getLaunchBinding();
    }
    let targetId = binding.sessionId;
    let targetToken = binding.bindingToken || null;
    // Prefer latest session if user clicked a new Start Lesson while Electron stayed open
    const latestResp = await fetch(`${API_BASE}/api/v1/cp3/sessions/latest`);
    const latest = await latestResp.json();
    if (latest.active && latest.session) {
      if (!targetId || latest.session.session_id !== state.sessionId) {
        targetId = latest.session.session_id;
        targetToken = latest.session.session_id === binding.sessionId ? targetToken : null;
      }
    }
    if (!targetId) return false;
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
    renderLessonBanner(acked, true);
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
      renderLessonBanner(snap, true);
    }
  } catch {
    // Non-fatal UI error
  }
}

// Keep Electron synced with newly started lessons automatically every 2.5s (lightweight GET)
setInterval(async () => {
  try {
    const r = await fetch(`${API_BASE}/api/v1/cp3/sessions/latest`);
    const d = await r.json();
    if (d.active && d.session && d.session.session_id !== state.sessionId) {
      await bindActiveTeachingSession();
    }
  } catch {
    // Non-fatal poll error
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
    state.warmInFlight ||
    !state.sourceId
  ) {
    return;
  }
  state.warmInFlight = true;
  try {
    const jpg = await window.hunarverseDesktop.captureSourceFrame(state.sourceId);
    if (!jpg || jpg.length === 0) return;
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
        if (settleGen !== state.generationId || state.userSpeaking || state.actionCheckInFlight) {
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

el("stepDoneBtn").addEventListener("click", () => sendSessionAction("done"));
el("stepRepeatBtn").addEventListener("click", () => sendSessionAction("repeat"));
el("stepHelpBtn").addEventListener("click", () => sendSessionAction("help"));

refreshSources().then(() => bindActiveTeachingSession());
