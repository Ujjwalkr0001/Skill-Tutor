/* The browser version of the original floating, hands-free tutor. */
class BrowserScreenTutor {
  constructor({ panel, video, previewWrap, annCanvas, changeSourceButton, status, caption, detail, stepTitle, wave, micButton,
    pauseButton, stopSpeakingButton, nextButton, endButton, popButton,
    onTranscript, onAnswer, onAction, onMuteChange, onPauseChange, onStop }) {
    Object.assign(this, { panel, video, previewWrap, annCanvas, changeSourceButton, status, caption, detail, stepTitle, wave,
      micButton, pauseButton, stopSpeakingButton, nextButton, endButton, popButton,
      onTranscript, onAnswer, onAction, onMuteChange, onPauseChange, onStop });
    this.panelHome = panel.parentNode;
    this.canvas = document.createElement("canvas");
    this.waveBars = Array.from(wave.children);
    this.generation = 0;
    this.sessionId = null;
    this.stream = null;
    this.micStream = null;
    this.audioContext = null;
    this.audioProcessor = null;
    this.recorder = null;
    this.audio = null;
    this.browserUtterance = null;
    this.popWindow = null;
    this.timer = null;
    this.voiceInFlight = false;
    this.speechActive = false;
    this.tutorSpeaking = false;
    this.muted = false;
    this.paused = false;
    this.inFlight = false;
    this.lastSpokenKey = "";
    this._spokenOrInFlightKeys = new Set();
    this.activeStreamController = null;
    this.activeStreamTurnSeq = 0;
    this.activeStreamSeq = 0;
    this.waitAction = false;
    this.waitActionLuma = null;
    this.lastCheckedLuma = null;
    this.lastActionCheckAt = 0;
    this.pendingActionChange = false;
    this.actionTimer = null;
    this.actionInFlight = false;
    this.prefetchInFlight = false;
    this.highlightsHidden = false;
    this.activeAnnotations = [];
    this.bridgeUrl = "http://127.0.0.1:47831";
    this.bridgeToken = null;
    this.bridgeSessionId = null;
    this.bridgeDisplayId = null;
    this.pendingStep = null;
    if (this.previewWrap && typeof ResizeObserver !== "undefined") {
      this._annResizeObserver = new ResizeObserver(() => this._drawAnnotations());
      this._annResizeObserver.observe(this.previewWrap);
    }
    this.popButton.hidden = !window.documentPictureInPicture;
    this.popButton.onclick = () => this.popOut();
    this.micButton.onclick = () => this.setMuted(!this.muted);
    this.pauseButton.onclick = () => this.setPaused(!this.paused);
    this.stopSpeakingButton.onclick = () => this.stopSpeaking();
    this.nextButton.onclick = () => this.onAction("done");
    this.endButton.onclick = () => this.stop();
    if (this.changeSourceButton) {
      this.changeSourceButton.hidden = true;
      this.changeSourceButton.onclick = () => this.changeSharingSource();
    }
  }

  setMode(label, mode, detail) {
    this.status.textContent = label;
    this.panel.dataset.mode = mode;
    if (detail !== undefined) this.detail.textContent = detail;
  }

  async popOut() {
    if (!window.documentPictureInPicture || !this.stream || this.popWindow) return;
    try {
      const popup = await window.documentPictureInPicture.requestWindow({ width: 360, height: 480 });
      this.popWindow = popup;
      const link = popup.document.createElement("link");
      link.rel = "stylesheet";
      link.href = new URL("/checkpoint3/browser-screen-tutor.css", window.location.origin).href;
      popup.document.head.append(link);
      const syncTheme = () => {
        const theme = document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
        popup.document.documentElement.setAttribute("data-theme", theme);
      };
      popup.document.documentElement.classList.add("in-pip-doc");
      popup.document.body.classList.add("pip-body");
      syncTheme();
      this.themeObserver = new MutationObserver(syncTheme);
      this.themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["data-theme"],
      });
      if (!this.returnButton) {
        const ret = document.createElement("button");
        ret.type = "button";
        ret.className = "tutor-return-button";
        ret.title = "Return tutor to page";
        ret.textContent = "Return";
        ret.onclick = () => { if (this.popWindow) this.popWindow.close(); };
        this.popButton.parentNode?.insertBefore(ret, this.popButton);
        this.returnButton = ret;
      }
      popup.document.body.append(this.panel);
      this.panel.classList.add("in-pip");
      this.popButton.hidden = true;
      popup.addEventListener("pagehide", () => this.restorePanel(), { once: true });
    } catch (error) {
      this.detail.textContent = `Pop out unavailable: ${error.message}`;
    }
  }

  restorePanel() {
    if (this.themeObserver) {
      this.themeObserver.disconnect();
      this.themeObserver = null;
    }
    this.panelHome.append(this.panel);
    this.panel.classList.remove("in-pip");
    this.popWindow = null;
    this.popButton.hidden = !window.documentPictureInPicture;
  }

  async start(stream, sessionId, snapshot) {
    this.stop(false);
    const generation = this.generation;
    this.stream = stream;
    this.sessionId = sessionId;
    this.video.srcObject = stream;
    this.video.muted = true;
    this.video.play().catch(() => {});
    this.panel.hidden = false;
    this.setMode("Connecting", "thinking", "Starting hands-free microphone...");
    stream.getVideoTracks()[0].addEventListener("ended", () => this.stop(), { once: true });
    try {
      await this.startMicrophone();
      if (this.generation !== generation) return;
      this.setMode("Listening", "listening", "Watching and listening hands-free");
    } catch (error) {
      this.setMode("Mic blocked", "error", "Allow microphone access to ask questions by voice.");
    }
    this.pairNativeAnnotationBridge(sessionId).then(() => this.inspectDisplaySurface());
    if (this.generation === generation) {
      this.updateLesson(snapshot);
      // Periodic 4s /api/v1/rt/live-tick RapidOCR polling disabled (HV-024):
      // matches desktop-companion/overlay.js and prevents 0.1 CPU contention on Render.
      // Screen frames are captured event-driven on speech start/end inside sendVoice().
    }
  }

  async startMicrophone() {
    const generation = this.generation;
    const micStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    if (this.generation !== generation || !this.sessionId) {
      micStream.getTracks().forEach(track => track.stop());
      return;
    }
    this.micStream = micStream;
    this.audioContext = new AudioContext();
    const source = this.audioContext.createMediaStreamSource(this.micStream);
    const processor = this.audioContext.createScriptProcessor(2048, 1, 1);
    const silent = this.audioContext.createGain();
    silent.gain.value = 0;
    source.connect(processor);
    processor.connect(silent);
    silent.connect(this.audioContext.destination);
    processor.onaudioprocess = event => this.processAudio(event.inputBuffer.getChannelData(0));
    this.audioProcessor = processor;
    await this.audioContext.resume();
  }

  processAudio(samples) {
    if (!this.sessionId || !this.stream) return;
    let sum = 0;
    for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
    const rms = Math.sqrt(sum / samples.length);
    const level = this.muted || this.paused ? 0 : Math.min(1, rms * 5);
    this.waveBars.forEach((bar, index) => {
      bar.style.height = `${5 + Math.round(level * (12 + (index % 5) * 4))}px`;
    });
    if (this.muted || this.paused || this.voiceInFlight) return;
    const now = performance.now();
    const threshold = this.tutorSpeaking ? 0.14 : 0.085;
    if (rms >= threshold) {
      this.silenceAt = 0;
      if (!this.speechActive) this.beginUtterance(now);
    } else if (this.speechActive) {
      if (!this.silenceAt) this.silenceAt = now;
      if (now - this.silenceAt >= 950) this.finishUtterance(now);
    }
    if (this.speechActive && now - this.speechStartedAt >= 20000) this.finishUtterance(now);
  }

  beginUtterance(now) {
    if (!this.micStream || typeof MediaRecorder === "undefined") return;
    try {
      if (this.tutorSpeaking) this.stopSpeaking();
      this.speechActive = true;
      this.speechStartedAt = now;
      this.silenceAt = 0;
      this.startFrame = this.frame().catch(() => null);
      // Warm prefetch cache event-driven while learner is speaking (zero polling, no duplicate calls).
      if (!this.prefetchInFlight) {
        this.prefetchInFlight = true;
        this.startFrame.then(frame => {
          if (!frame || !this.sessionId) return;
          const pfd = new FormData();
          pfd.append("session_id", this.sessionId);
          pfd.append("screenshot", frame, "prefetch.jpg");
          return fetch("/api/v1/demo/prefetch-screen", { method: "POST", body: pfd });
        }).catch(() => {}).finally(() => { this.prefetchInFlight = false; });
      }
      const pieces = [];
      const recorder = new MediaRecorder(this.micStream);
      this.recorder = recorder;
      recorder.ondataavailable = event => { if (event.data.size) pieces.push(event.data); };
      recorder.onstop = () => {
        if (!this.recordingShouldSend || !this.sessionId || !pieces.length) {
          this.voiceInFlight = false;
          return;
        }
        const mime = (recorder.mimeType || "audio/webm").split(";")[0];
        this.sendVoice(new Blob(pieces, { type: mime }), this.startFrame, mime);
      };
      recorder.start();
      this.setMode("Listening", "listening", "You are speaking...");
    } catch (error) {
      this.speechActive = false;
      this.detail.textContent = `Microphone recording unavailable: ${error.message}`;
    }
  }

  finishUtterance(now) {
    if (!this.speechActive) return;
    this.speechActive = false;
    this.silenceAt = 0;
    this.recordingShouldSend = now - this.speechStartedAt >= 350 && !this.muted && !this.paused;
    this.voiceInFlight = this.recordingShouldSend;
    if (this.recorder?.state === "recording") this.recorder.stop();
    if (!this.recordingShouldSend) this.setMode("Listening", "listening", "Watching and listening hands-free");
  }

  setMuted(muted) {
    this.muted = muted;
    if (muted && this.speechActive) this.finishUtterance(performance.now());
    this.micButton.textContent = muted ? "Unmute mic" : "Mute mic";
    this.micButton.classList.toggle("is-active", muted);
    this.onMuteChange(muted);
    if (!this.tutorSpeaking) this.setMode(muted ? "Muted" : "Listening", muted ? "paused" : "listening");
  }

  setPaused(paused) {
    this.paused = paused;
    if (paused && this.speechActive) this.finishUtterance(performance.now());
    this.pauseButton.textContent = paused ? "Resume" : "Pause";
    this.pauseButton.classList.toggle("is-active", paused);
    this.onPauseChange(paused);
    if (this.sessionId) this.onAction(paused ? "pause" : "resume");
    if (!this.tutorSpeaking) this.setMode(paused ? "Paused" : "Listening", paused ? "paused" : "listening");
  }

  async frame() {
    if (!this.stream || this.video.readyState < 2) return null;
    // The server caps live OCR frames at 800 px, so avoid sending larger JPEGs.
    const width = Math.min(this.video.videoWidth, 800);
    if (!width) return null;
    this.canvas.width = width;
    this.canvas.height = Math.round(width * this.video.videoHeight / this.video.videoWidth);
    this.canvas.getContext("2d").drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
    return new Promise(resolve => this.canvas.toBlob(resolve, "image/jpeg", 0.7));
  }

  async tick() {
    if (this.inFlight || this.paused || this.speechActive || this.voiceInFlight || !this.sessionId) return;
    this.inFlight = true;
    try {
      const frame = await this.frame();
      if (!frame) return;
      const body = new FormData();
      body.append("session_id", this.sessionId);
      body.append("language", document.getElementById("langSelect").value || "hi-IN");
      body.append("screenshot", frame, "screen.jpg");
      const response = await fetch("/api/v1/rt/live-tick", { method: "POST", body });
      if (!response.ok) throw new Error(`Screen check failed (${response.status})`);
      const result = await response.json();
      if (result.caption && !this.speechActive && !this.voiceInFlight) {
        this.caption.textContent = result.caption;
        if (result.audio_base64) this.playAudio(result.audio_base64, "audio/wav", result.caption,
          document.getElementById("langSelect").value || "hi-IN");
      }
    } catch (error) {
      this.detail.textContent = error.message;
    } finally {
      this.inFlight = false;
    }
  }

  finishSpeech() {
    this.tutorSpeaking = false;
    this.setMode(this.muted ? "Muted" : "Listening", this.muted ? "paused" : "listening",
      "Watching and listening hands-free");
    if (this.pendingStep) {
      const pending = this.pendingStep;
      this.pendingStep = null;
      this.speakStepInstruction(pending);
    }
  }

  speakWithBrowser(text, language, reason = "") {
    if (!text || !window.speechSynthesis || typeof SpeechSynthesisUtterance === "undefined") {
      this.setMode("Voice unavailable", "error", reason || "Speech playback is unavailable in this browser.");
      return;
    }
    this.stopSpeaking();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = language || "hi-IN";
    utterance.rate = 1;
    this.browserUtterance = utterance;
    this.tutorSpeaking = true;
    this.setMode("Tutor speaking", "speaking", "Browser voice is speaking. You can interrupt by speaking.");
    utterance.onend = () => {
      if (this.browserUtterance !== utterance) return;
      this.browserUtterance = null;
      this.finishSpeech();
    };
    utterance.onerror = event => {
      if (this.browserUtterance !== utterance) return;
      this.browserUtterance = null;
      this.tutorSpeaking = false;
      this.setMode("Voice unavailable", "error", `Browser speech failed (${event.error || "unknown"}).`);
    };
    try {
      window.speechSynthesis.speak(utterance);
    } catch (error) {
      this.browserUtterance = null;
      this.tutorSpeaking = false;
      this.setMode("Voice unavailable", "error", `Browser speech failed: ${error.message}`);
    }
  }

  playAudio(base64, mime, fallbackText = "", language = "hi-IN") {
    this.stopSpeaking();
    this.audio = new Audio(`data:${mime};base64,${base64}`);
    const current = this.audio;
    this.tutorSpeaking = true;
    this.setMode("Tutor speaking", "speaking", "You can interrupt by speaking.");
    const done = () => {
      if (this.audio !== current) return;
      this.audio = null;
      this.finishSpeech();
    };
    const failed = error => {
      if (this.audio !== current) return;
      this.audio = null;
      this.tutorSpeaking = false;
      this.speakWithBrowser(fallbackText, language, `Audio playback failed: ${error?.message || "unknown"}`);
    };
    current.onended = done;
    current.onerror = failed;
    current.play().catch(failed);
  }

  stopSpeaking() {
    const wasSpeaking = this.tutorSpeaking;
    if (this.audio) {
      this.audio.pause();
      this.audio = null;
    }
    if (this.browserUtterance) {
      this.browserUtterance = null;
      window.speechSynthesis.cancel();
    }
    this.tutorSpeaking = false;
    if (wasSpeaking && this.sessionId) {
      this.setMode(this.muted ? "Muted" : "Listening", this.muted ? "paused" : "listening",
        "Watching and listening hands-free");
    }
  }

  _stepSpeakKey(snapshot) {
    if (!snapshot) return "";
    const sid = snapshot.session_id || this.sessionId || "";
    return `${sid}:${snapshot.current_step_id || ""}:${snapshot.retry_count ?? 0}`;
  }

  async speakStepInstruction(snapshot) {
    if (!snapshot || !this.sessionId || this.speechActive || this.voiceInFlight) return;
    const text = snapshot.learner_speech || snapshot.current_instruction;
    if (!text) return;
    const key = this._stepSpeakKey(snapshot);
    if (key && this._spokenOrInFlightKeys.has(key)) return;
    if (key) this._spokenOrInFlightKeys.add(key);
    const sessionId = this.sessionId;
    const language = snapshot.language_config?.speech_synthesis_language || snapshot.language || "hi-IN";
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch("/api/v1/demo/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          session_id: sessionId,
          text,
          language,
        }),
      });
      if (!response.ok) throw new Error(`Speech service failed (${response.status})`);
      const result = await response.json();
      if (this.sessionId !== sessionId) return;
      if (this.speechActive || this.voiceInFlight) {
        if (key) this._spokenOrInFlightKeys.delete(key);
        this.pendingStep = snapshot;
        return;
      }
      if (!result.audio_base64) throw new Error("Speech service returned no audio");
      this.playAudio(result.audio_base64,
        result.audio_mime_type || result.audio_mime || "audio/wav", text, language);
    } catch (error) {
      if (this.sessionId !== sessionId) return;
      if (this.speechActive || this.voiceInFlight) {
        if (key) this._spokenOrInFlightKeys.delete(key);
        this.pendingStep = snapshot;
      } else {
        this.speakWithBrowser(text, language, error.name === "AbortError"
          ? "Speech service timed out" : error.message);
      }
    } finally {
      clearTimeout(timeout);
    }
  }

  updateLesson(snapshot) {
    if (!snapshot || snapshot.session_id !== this.sessionId) return;
    this.stepTitle.textContent = `Step ${snapshot.current_step_index} of ${snapshot.total_steps}: ${snapshot.lesson_title}`;
    const key = this._stepSpeakKey(snapshot);
    if (key === this.lastSpokenKey) return;
    this.lastSpokenKey = key;
    this.caption.textContent = snapshot.learner_speech || snapshot.current_instruction || "";
    if (this.voiceInFlight || this.speechActive) this.pendingStep = snapshot;
    else this.speakStepInstruction(snapshot);
  }

  sendPlaybackAck(turnSeq, seq, status) {
    if (!this.sessionId || !turnSeq || !seq) return;
    const body = new FormData();
    body.append("session_id", this.sessionId);
    body.append("turn_id", String(turnSeq));
    body.append("seq", String(seq));
    body.append("status", status);
    fetch("/api/v1/demo/playback-ack", { method: "POST", body }).catch(() => {});
  }

  sampleLuma() {
    if (!this.stream || this.video.readyState < 2 || !this.video.videoWidth) return null;
    const c = this._lumaCanvas || (this._lumaCanvas = document.createElement("canvas"));
    c.width = 64;
    c.height = 36;
    const ctx = c.getContext("2d");
    ctx.drawImage(this.video, 0, 0, 64, 36);
    const data = ctx.getImageData(0, 0, 64, 36).data;
    const out = new Uint8Array(64 * 36);
    for (let i = 0, j = 0; i < data.length; i += 4, j++) {
      out[j] = (data[i] * 77 + data[i + 1] * 150 + data[i + 2] * 29) >> 8;
    }
    return out;
  }

  lumaDiff(a, b) {
    if (!a || !b || a.length !== b.length) return 0;
    let sum = 0;
    for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
    return sum / (a.length * 255);
  }

  armActionCheck() {
    this.waitAction = true;
    this.waitActionLuma = this.sampleLuma();
    this.lastCheckedLuma = this.waitActionLuma;
    this.pendingActionChange = false;
    if (this.actionTimer) clearInterval(this.actionTimer);
    // Lightweight client-side luma check only: ZERO OCR / ZERO cloud calls until screen changes.
    this.actionTimer = setInterval(() => this.checkActionIfChanged(), 2000);
  }

  clearActionCheck() {
    this.waitAction = false;
    this.waitActionLuma = null;
    this.lastCheckedLuma = null;
    this.pendingActionChange = false;
    if (this.actionTimer) { clearInterval(this.actionTimer); this.actionTimer = null; }
  }

  async checkActionIfChanged() {
    if (!this.waitAction || this.actionInFlight || this.paused || this.speechActive || this.voiceInFlight || this.tutorSpeaking || !this.sessionId) return;
    const cur = this.sampleLuma();
    if (!cur || !this.waitActionLuma) return;
    const diffFromBase = this.lumaDiff(this.waitActionLuma, cur);
    const diffFromLast = this.lastCheckedLuma ? this.lumaDiff(this.lastCheckedLuma, cur) : diffFromBase;
    // Ignore static screens and minor cursor-only jitter (< 0.012).
    if (diffFromBase < 0.012) {
      this.pendingActionChange = false;
      return;
    }
    // Deduplicate already-checked identical states.
    if (diffFromLast < 0.008) return;
    // Debounce: require cooldown of 2500ms and confirmation across one tick for large shifts.
    const now = performance.now();
    if (diffFromBase > 0.12 && !this.pendingActionChange) {
      this.pendingActionChange = true;
      return;
    }
    if (now - this.lastActionCheckAt < 2500) return;
    this.pendingActionChange = false;
    this.lastActionCheckAt = now;
    this.lastCheckedLuma = cur;
    this.actionInFlight = true;
    const sessionId = this.sessionId;
    try {
      const frame = await this.frame();
      if (!frame || this.sessionId !== sessionId) return;
      const body = new FormData();
      body.append("session_id", sessionId);
      body.append("language", document.getElementById("langSelect").value || "hi-IN");
      body.append("screenshot", frame, "action.jpg");
      const resp = await fetch("/api/v1/demo/check-action", { method: "POST", body });
      if (!resp.ok || this.sessionId !== sessionId) return;
      const res = await resp.json();
      this.waitActionLuma = cur;
      if (res.answer && !res.silent) {
        this.caption.textContent = res.answer;
        this.onAnswer(res.answer);
        if (res.audio_base64) {
          this.playAudio(res.audio_base64, res.audio_mime || "audio/mpeg", res.answer,
            document.getElementById("langSelect").value || "hi-IN");
        }
        if (res.completed || res.advanced) this.clearActionCheck();
      }
    } catch {
      // Non-fatal; retry on next visible screen change.
    } finally {
      this.actionInFlight = false;
    }
  }

  async pairNativeAnnotationBridge(sessionId, force = false) {
    if (!sessionId) return false;
    if (!force && this.bridgeToken && this.bridgeSessionId === sessionId) return true;
    this.bridgeToken = null;
    this.bridgeSessionId = null;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 800);
    try {
      const hResp = await fetch(`${this.bridgeUrl}/health`, { signal: ctrl.signal, cache: "no-store" });
      if (!hResp.ok) return false;
      const health = await hResp.json();
      const validIdentity = !health?.app || health.app === "hunarverse-annotation-helper";
      if (!health?.ok || health.mode !== "annotation_only" || !validIdentity) return false;
      const primary = (health.displays || []).find(d => d.primary) || (health.displays || [])[0];
      const pResp = await fetch(`${this.bridgeUrl}/pair`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId }),
        signal: ctrl.signal,
      });
      if (!pResp.ok) return false;
      const paired = await pResp.json();
      if (this.sessionId !== sessionId || !paired.bridge_token) return false;
      this.bridgeToken = paired.bridge_token;
      this.bridgeSessionId = sessionId;
      this.bridgeDisplayId = primary?.id || null;
      this.detail.textContent = "Native desktop annotations connected";
      console.info(`[HV-027 BRIDGE] paired session=${sessionId} display=${this.bridgeDisplayId}`);
      return true;
    } catch {
      this.bridgeToken = null;
      this.bridgeSessionId = null;
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  inspectDisplaySurface() {
    const track = this.stream?.getVideoTracks?.()[0];
    const surface = track?.getSettings?.().displaySurface || "";
    const isMonitor = !surface || surface === "monitor";
    const hasNative = Boolean(this.bridgeToken && this.bridgeSessionId === this.sessionId);
    if (!isMonitor && hasNative) {
      this.detail.textContent = "Tab or window shared — direct on-screen highlights require Entire Screen.";
      if (this.changeSourceButton) this.changeSourceButton.hidden = false;
      this.clearNativeAnnotationsBridge();
    } else if (this.changeSourceButton) {
      this.changeSourceButton.hidden = true;
    }
    return isMonitor;
  }

  async changeSharingSource() {
    if (!navigator.mediaDevices?.getDisplayMedia || !this.sessionId) return;
    try {
      const nextStream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
      const oldStream = this.stream;
      this.stream = nextStream;
      this.video.srcObject = nextStream;
      this.video.play().catch(() => {});
      nextStream.getVideoTracks()[0].addEventListener("ended", () => this.stop(), { once: true });
      if (oldStream) oldStream.getTracks().forEach(t => t.stop());
      this.clearAnnotations();
      const ok = this.inspectDisplaySurface();
      if (ok) {
        this.detail.textContent = this.bridgeToken
          ? "Entire Screen shared — direct on-screen annotations enabled."
          : "Watching and listening hands-free";
      }
    } catch (error) {
      this.detail.textContent = `Sharing source unchanged: ${error.message}`;
    }
  }

  async forwardAnnotationsToBridge(anns) {
    if (!this.sessionId) return false;
    // Only monitor-level capture shares 1:1 normalized coordinates with the native full-screen overlay.
    // Tab/window captures omit browser chrome/banners and shift boxes vertically.
    const track = this.stream?.getVideoTracks?.()[0];
    const surface = track?.getSettings?.().displaySurface;
    if (surface && surface !== "monitor") {
      this.detail.textContent = "Share Entire Screen for pixel-exact desktop highlights";
      console.info(`[HV-027 BRIDGE] skipped native overlay for non-monitor displaySurface=${surface}`);
      return false;
    }
    const sid = this.sessionId;
    const mappedAnns = anns.map(a => ({
      ...a,
      display_id: a.display_id || this.bridgeDisplayId || undefined,
    }));
    const renderPayload = JSON.stringify({
      session_id: sid,
      annotations: mappedAnns,
    });
    // Capture current preview frame once as compact JPEG for optional local WinOCR snapping
    // (0 bytes / 0 OCR load on Render).
    let snapPayload = null;
    try {
      const video = this.video;
      if (video && video.videoWidth > 0 && video.videoHeight > 0 && mappedAnns.length > 0) {
        const scale = Math.min(1, 1280 / video.videoWidth);
        const c = document.createElement("canvas");
        c.width = Math.round(video.videoWidth * scale);
        c.height = Math.round(video.videoHeight * scale);
        c.getContext("2d")?.drawImage(video, 0, 0, c.width, c.height);
        const dataUrl = c.toDataURL("image/jpeg", 0.85);
        const hashKey = `${c.width}x${c.height}:${dataUrl.length}:${dataUrl.slice(-32)}`;
        snapPayload = JSON.stringify({
          session_id: sid,
          frame_hash: hashKey,
          frame_base64: dataUrl,
          annotations: mappedAnns,
        });
      }
    } catch {
      snapPayload = null;
    }
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!this.bridgeToken || this.bridgeSessionId !== sid) {
        const paired = await this.pairNativeAnnotationBridge(sid, attempt > 0);
        if (!paired) return false;
      }
      try {
        let resp = null;
        if (snapPayload) {
          resp = await fetch(`${this.bridgeUrl}/annotations/snap-and-render`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-HV-Bridge-Token": this.bridgeToken,
            },
            body: snapPayload,
          });
        }
        // Backward compatibility with v0.1.1 helper (returns 404 on snap-and-render).
        if (!resp || resp.status === 404) {
          resp = await fetch(`${this.bridgeUrl}/annotations/render`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-HV-Bridge-Token": this.bridgeToken,
            },
            body: renderPayload,
          });
        }
        if (resp.ok) {
          console.info(`[HV-027 BRIDGE] rendered count=${anns.length} session=${sid}`);
          return true;
        }
        // Auth/session mismatch (e.g. helper restarted) -> re-pair once.
        this.bridgeToken = null;
        this.bridgeSessionId = null;
      } catch {
        this.bridgeToken = null;
        this.bridgeSessionId = null;
      }
    }
    this.detail.textContent = "Using browser preview annotations";
    return false;
  }

  clearNativeAnnotationsBridge() {
    if (!this.bridgeToken || !this.sessionId) return;
    fetch(`${this.bridgeUrl}/annotations/clear`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-HV-Bridge-Token": this.bridgeToken,
      },
      body: JSON.stringify({ session_id: this.sessionId }),
    }).catch(() => {});
  }

  setHighlightsHidden(hidden) {
    this.highlightsHidden = Boolean(hidden);
    if (this.highlightsHidden) {
      if (this.previewWrap) this.previewWrap.classList.remove("has-annotations");
      this._clearCanvas();
      this.clearNativeAnnotationsBridge();
    } else if (this.activeAnnotations.length) {
      this.renderAnnotations(this.activeAnnotations, false);
    }
  }

  clearAnnotations() {
    this.activeAnnotations = [];
    if (this.previewWrap) this.previewWrap.classList.remove("has-annotations");
    this._clearCanvas();
    this.clearNativeAnnotationsBridge();
  }

  renderAnnotations(anns, clearExplicit = true) {
    const valid = Array.isArray(anns)
      ? anns.filter(a => a && a.normalized_box && Number.isFinite(a.normalized_box.nx1) && Number.isFinite(a.normalized_box.ny1) && Number.isFinite(a.normalized_box.nx2) && Number.isFinite(a.normalized_box.ny2) && a.normalized_box.nx2 > a.normalized_box.nx1 && a.normalized_box.ny2 > a.normalized_box.ny1)
      : [];
    if (!valid.length) {
      if (clearExplicit) this.clearAnnotations();
      return;
    }
    this.activeAnnotations = valid;
    if (this.highlightsHidden) return;
    // Try native desktop overlay helper first; fall back to browser preview canvas if unavailable.
    this.forwardAnnotationsToBridge(valid).then(sentNative => {
      if (sentNative && this.previewWrap) {
        this.previewWrap.classList.remove("has-annotations");
        this._clearCanvas();
      } else if (!this.highlightsHidden && this.activeAnnotations.length) {
        if (this.previewWrap) this.previewWrap.classList.add("has-annotations");
        this._drawAnnotations();
      }
    });
  }

  _clearCanvas() {
    if (!this.annCanvas) return;
    const ctx = this.annCanvas.getContext("2d");
    if (ctx) ctx.clearRect(0, 0, this.annCanvas.width, this.annCanvas.height);
  }

  _drawAnnotations() {
    if (!this.annCanvas || !this.video || !this.previewWrap) return;
    if (this.highlightsHidden || !this.activeAnnotations.length) {
      this._clearCanvas();
      return;
    }
    const cw = this.previewWrap.clientWidth || 0;
    const ch = this.previewWrap.clientHeight || 0;
    if (!cw || !ch) return;
    const dpr = Math.max(1, (this.popWindow?.devicePixelRatio || window.devicePixelRatio || 1));
    this.annCanvas.width = Math.round(cw * dpr);
    this.annCanvas.height = Math.round(ch * dpr);
    const ctx = this.annCanvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cw, ch);

    // Account for object-fit: contain aspect ratio and letterboxing.
    const vw = this.video.videoWidth || cw;
    const vh = this.video.videoHeight || ch;
    const scale = Math.min(cw / vw, ch / vh);
    const rw = vw * scale;
    const rh = vh * scale;
    const ox = (cw - rw) / 2;
    const oy = (ch - rh) / 2;

    for (const ann of this.activeAnnotations) {
      const b = ann.normalized_box;
      const x = ox + Math.max(0, Math.min(1, b.nx1)) * rw;
      const y = oy + Math.max(0, Math.min(1, b.ny1)) * rh;
      const w = Math.max(8, (Math.max(0, Math.min(1, b.nx2)) - Math.max(0, Math.min(1, b.nx1))) * rw);
      const h = Math.max(8, (Math.max(0, Math.min(1, b.ny2)) - Math.max(0, Math.min(1, b.ny1))) * rh);
      const style = ann.visual_style || {};
      ctx.strokeStyle = style.stroke || "#38bdf8";
      ctx.fillStyle = style.fill || "rgba(56, 189, 248, 0.20)";
      ctx.lineWidth = Math.max(2, Number(style.strokeWidth) || 2.5);
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, w, h, 4);
      else ctx.rect(x, y, w, h);
      ctx.fill();
      ctx.stroke();

      const label = String(ann.badge_label || style.badgeLabel || "").trim().slice(0, 24);
      if (label) {
        ctx.font = "600 10px system-ui, -apple-system, sans-serif";
        const tw = ctx.measureText(label).width + 8;
        const lx = Math.max(2, Math.min(cw - tw - 2, x));
        const ly = y >= 16 ? y - 15 : y + h + 2;
        ctx.fillStyle = "#0ea5e9";
        ctx.fillRect(lx, ly, tw, 13);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(label, lx + 4, ly + 10);
      }
    }
  }

  playAudioBlobAsync(base64, mime, fallbackText, language, onPlaying) {
    return new Promise(resolve => {
      this.stopSpeaking();
      const current = new Audio(`data:${mime};base64,${base64}`);
      this.audio = current;
      this.tutorSpeaking = true;
      this.setMode("Tutor speaking", "speaking", "You can interrupt by speaking.");
      current.onplaying = () => {
        if (this.audio === current && onPlaying) onPlaying();
      };
      const done = () => {
        if (this.audio !== current) { resolve(false); return; }
        this.audio = null;
        this.tutorSpeaking = false;
        resolve(true);
      };
      const failed = error => {
        if (this.audio !== current) { resolve(false); return; }
        this.audio = null;
        this.tutorSpeaking = false;
        this.speakWithBrowser(fallbackText, language, `Audio playback failed: ${error?.message || "unknown"}`);
        resolve(false);
      };
      current.onended = done;
      current.onerror = failed;
      current.play().catch(failed);
    });
  }

  async sendVoice(audioBlob, startFramePromise, mime) {
    const sessionId = this.sessionId;
    if (!sessionId || !audioBlob.size) { this.voiceInFlight = false; return; }
    const turnGen = this.generation;
    const tSendStart = performance.now();
    const langVal = document.getElementById("langSelect").value || "hi-IN";
    const clientTurnId = `br_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    if (this.activeStreamController) {
      this.activeStreamController.abort();
      this.activeStreamController = null;
    }
    const controller = new AbortController();
    this.activeStreamController = controller;
    let emittedCount = 0;
    let fallbackAllowed = true;
    let needFallback = false;
    try {
      this.setMode("Thinking", "thinking", "Understanding your question...");
      const body = new FormData();
      body.append("session_id", sessionId);
      body.append("client_turn_id", clientTurnId);
      body.append("language", langVal);
      body.append("audio", audioBlob, mime === "audio/mp4" ? "question.mp4" : "question.webm");
      const startFrame = await startFramePromise;
      if (startFrame) body.append("frame_start", startFrame, "start.jpg");
      const endFrame = await this.frame();
      if (endFrame) body.append("frame_end", endFrame, "end.jpg");

      // Prefer existing SSE streaming endpoint (Modules 26.6-26.6.2) for lower TTFA.
      try {
        const sResp = await fetch("/api/v1/demo/ask-live-stream", {
          method: "POST",
          body,
          signal: controller.signal,
        });
        if (!sResp.ok || !sResp.body) {
          needFallback = true;
        } else {
          const reader = sResp.body.getReader();
          const decoder = new TextDecoder();
          let buf = "";
          let firstAudibleLogged = false;
          const phraseQueue = [];
          let playing = false;
          let nextMode = null;
          let streamDoneTurnSeq = 0;
          let turnHasAnnotation = false;
          const drain = async () => {
            if (playing) return;
            playing = true;
            try {
              while (phraseQueue.length && this.sessionId === sessionId && this.generation === turnGen) {
                const ph = phraseQueue.shift();
                this.activeStreamTurnSeq = Number(ph.turn_seq || streamDoneTurnSeq || 0);
                this.activeStreamSeq = Number(ph.seq || 0);
                if (ph.say_text) {
                  this.caption.textContent = ph.say_text;
                  this.onAnswer(ph.say_text);
                }
                const phAnns = Array.isArray(ph.annotations) ? ph.annotations : [];
                if (phAnns.length > 0) turnHasAnnotation = true;
                this.renderAnnotations(phAnns, Boolean(ph.clear_annotations) && !turnHasAnnotation);
                if (ph.audio_base64) {
                  const completed = await this.playAudioBlobAsync(
                    ph.audio_base64,
                    ph.audio_mime || "audio/mpeg",
                    ph.say_text || "",
                    ph.language_code || langVal,
                    () => {
                      if (!firstAudibleLogged) {
                        firstAudibleLogged = true;
                        const ttfa = Math.round(performance.now() - tSendStart);
                        console.info(`[HV-024 BROWSER FIRST AUDIBLE] turn=${clientTurnId} ms=${ttfa}`);
                      }
                      this.sendPlaybackAck(this.activeStreamTurnSeq, this.activeStreamSeq, "playback_started");
                    }
                  );
                  this.sendPlaybackAck(
                    this.activeStreamTurnSeq,
                    this.activeStreamSeq,
                    completed ? "playback_completed" : "interrupted"
                  );
                  this.activeStreamSeq = 0;
                }
              }
            } finally {
              playing = false;
              if (!this.tutorSpeaking && this.sessionId === sessionId) {
                if (nextMode === "WAIT_ACTION") this.armActionCheck();
                this.setMode(this.muted ? "Muted" : "Listening", this.muted ? "paused" : "listening",
                  "Watching and listening hands-free");
              }
            }
          };

          while (this.sessionId === sessionId && this.generation === turnGen) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            let sep = buf.indexOf("\n\n");
            while (sep >= 0) {
              const block = buf.slice(0, sep);
              buf = buf.slice(sep + 2);
              sep = buf.indexOf("\n\n");
              const line = block.split("\n").find(l => l.startsWith("data:"));
              if (!line) continue;
              let ev = null;
              try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
              if (ev.type === "meta" && ev.transcript) {
                this.onTranscript(ev.transcript);
              } else if (ev.type === "phrase") {
                emittedCount += 1;
                fallbackAllowed = false;
                phraseQueue.push(ev);
                drain();
              } else if (ev.type === "done") {
                nextMode = ev.next_mode || null;
                streamDoneTurnSeq = Number(ev.turn_seq || 0);
                if (nextMode === "WAIT_ACTION" && !playing && !phraseQueue.length) {
                  this.armActionCheck();
                }
              } else if (ev.type === "error") {
                fallbackAllowed = ev.fallback_allowed !== false && emittedCount === 0;
                if (fallbackAllowed) needFallback = true;
                else this.detail.textContent = ev.detail || "Streaming error";
              }
            }
          }
          // Wait for queued phrases to finish before clearing voiceInFlight.
          while (playing && this.sessionId === sessionId && this.generation === turnGen) {
            await new Promise(r => setTimeout(r, 80));
          }
        }
      } catch (streamErr) {
        if (streamErr.name === "AbortError") return;
        needFallback = emittedCount === 0 && fallbackAllowed;
      }

      if (needFallback && emittedCount === 0 && this.sessionId === sessionId && this.generation === turnGen) {
        const response = await fetch("/api/v1/demo/ask-live", {
          method: "POST",
          body,
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`Voice request failed (${response.status})`);
        const result = await response.json();
        if (this.sessionId !== sessionId || this.generation !== turnGen) return;
        if (result.transcript) this.onTranscript(result.transcript);
        if (result.answer) {
          this.caption.textContent = result.answer;
          this.onAnswer(result.answer);
        }
        if (result.audio_base64) {
          this.playAudio(result.audio_base64, result.audio_mime || "audio/wav",
            result.answer || "", langVal);
        } else if (result.answer) {
          this.speakWithBrowser(result.answer, langVal, "Speech service returned no audio");
        } else {
          this.setMode("Listening", "listening", "Watching and listening hands-free");
        }
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        this.setMode("Listening", "listening", error.message);
      }
    } finally {
      if (this.activeStreamController === controller) this.activeStreamController = null;
      this.voiceInFlight = false;
      if (this.pendingStep && !this.tutorSpeaking) {
        const pending = this.pendingStep;
        this.pendingStep = null;
        this.speakStepInstruction(pending);
      }
    }
  }

  stop(notify = true) {
    this.generation++;
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    this.clearActionCheck();
    this.clearAnnotations();
    if (this.changeSourceButton) this.changeSourceButton.hidden = true;
    this.bridgeToken = null;
    this.bridgeSessionId = null;
    this.bridgeDisplayId = null;
    if (this.activeStreamSeq > 0 && this.activeStreamTurnSeq > 0) {
      this.sendPlaybackAck(this.activeStreamTurnSeq, this.activeStreamSeq, "interrupted");
      this.activeStreamSeq = 0;
    }
    if (this.activeStreamController) {
      this.activeStreamController.abort();
      this.activeStreamController = null;
    }
    this.recordingShouldSend = false;
    this.speechActive = false;
    this.voiceInFlight = false;
    if (this.recorder?.state === "recording") this.recorder.stop();
    this.recorder = null;
    if (this.audioProcessor) this.audioProcessor.disconnect();
    this.audioProcessor = null;
    if (this.audioContext) this.audioContext.close().catch(() => {});
    this.audioContext = null;
    if (this.micStream) this.micStream.getTracks().forEach(track => track.stop());
    this.micStream = null;
    if (this.stream) this.stream.getTracks().forEach(track => track.stop());
    this.stream = null;
    this.sessionId = null;
    this.video.srcObject = null;
    this.stopSpeaking();
    if (this.popWindow) {
      const popup = this.popWindow;
      this.restorePanel();
      popup.close();
    }
    this.panel.hidden = true;
    this.muted = false;
    this.paused = false;
    this.micButton.textContent = "Mute mic";
    this.micButton.classList.toggle("is-active", false);
    this.pauseButton.textContent = "Pause";
    this.pauseButton.classList.toggle("is-active", false);
    this.onMuteChange(false);
    this.onPauseChange(false);
    this.lastSpokenKey = "";
    this._spokenOrInFlightKeys.clear();
    this.pendingStep = null;
    if (notify) this.onStop();
  }
}

window.BrowserScreenTutor = BrowserScreenTutor;
