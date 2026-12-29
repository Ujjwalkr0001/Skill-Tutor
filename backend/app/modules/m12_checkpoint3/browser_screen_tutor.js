/* Browser capture stays on the learner's device; only selected frames and voice turns reach the API. */
class BrowserScreenTutor {
  constructor({ panel, video, status, caption, micButton, popButton, onTranscript, onAnswer, onStop }) {
    Object.assign(this, { panel, video, status, caption, micButton, popButton, onTranscript, onAnswer, onStop });
    this.panelHome = panel.parentNode;
    this.popWindow = null;
    this.stream = null;
    this.micStream = null;
    this.recorder = null;
    this.timer = null;
    this.inFlight = false;
    this.paused = false;
    this.audio = null;
    this.sessionId = null;
    this.canvas = document.createElement("canvas");
    this.micButton.addEventListener("click", () => this.toggleVoice());
    this.popButton.hidden = !window.documentPictureInPicture;
    this.popButton.addEventListener("click", () => this.popOut());
  }

  async popOut() {
    if (!window.documentPictureInPicture || !this.stream || this.popWindow) return;
    try {
      const popup = await window.documentPictureInPicture.requestWindow({ width: 360, height: 390 });
      this.popWindow = popup;
      const style = popup.document.createElement("style");
      style.textContent = "body{margin:0;font:14px system-ui;background:#fff}.screen-tutor-panel{padding:14px;box-sizing:border-box}.screen-tutor-panel video{display:none}.row{display:flex;gap:8px;align-items:center;justify-content:space-between}button{cursor:pointer;padding:8px;border:1px solid #bbb;border-radius:8px;background:#fff}#screenTutorMic{background:#171212;color:#fff}.muted{color:#666}p{margin:8px 0}";
      popup.document.head.append(style);
      popup.document.body.append(this.panel);
      this.popButton.hidden = true;
      popup.addEventListener("pagehide", () => this.restorePanel(), { once: true });
    } catch (error) {
      this.status.textContent = `Could not keep tutor on top: ${error.message}`;
    }
  }

  restorePanel() {
    this.panelHome.append(this.panel);
    this.popWindow = null;
    this.popButton.hidden = !window.documentPictureInPicture;
  }

  start(stream, sessionId) {
    this.stop(false);
    this.stream = stream;
    this.sessionId = sessionId;
    this.video.srcObject = stream;
    this.video.muted = true;
    this.video.play().catch(() => {});
    this.panel.hidden = false;
    this.status.textContent = "Screen shared. Tutor is watching for your next step.";
    stream.getVideoTracks()[0].addEventListener("ended", () => this.stop(true), { once: true });
    this.timer = setInterval(() => this.tick(), 4000);
    setTimeout(() => this.tick(), 700);
  }

  async frame() {
    if (!this.stream || this.video.readyState < 2) return null;
    const width = Math.min(this.video.videoWidth, 1280);
    if (!width) return null;
    this.canvas.width = width;
    this.canvas.height = Math.round(width * this.video.videoHeight / this.video.videoWidth);
    this.canvas.getContext("2d").drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
    return new Promise(resolve => this.canvas.toBlob(resolve, "image/jpeg", 0.7));
  }

  async tick() {
    if (this.inFlight || this.paused || !this.stream || !this.sessionId) return;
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
      if (result.ui_status) this.status.textContent = result.ui_status.replaceAll("_", " ");
      if (result.caption) this.caption.textContent = result.caption;
      if (result.audio_base64) this.playAudio(result.audio_base64, "audio/wav");
    } catch (error) {
      this.status.textContent = error.message;
    } finally {
      this.inFlight = false;
    }
  }

  playAudio(base64, mime) {
    if (this.audio) this.audio.pause();
    this.audio = new Audio(`data:${mime};base64,${base64}`);
    this.audio.play().catch(() => {});
  }

  async toggleVoice() {
    if (this.recorder && this.recorder.state === "recording") {
      this.recorder.stop();
      this.micButton.textContent = "Ask by voice";
      return;
    }
    if (!this.sessionId || !this.stream) return;
    try {
      if (!this.micStream) this.micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const startFrame = await this.frame();
      const pieces = [];
      const recorder = new MediaRecorder(this.micStream);
      this.recorder = recorder;
      recorder.addEventListener("dataavailable", event => {
        if (event.data.size) pieces.push(event.data);
      });
      recorder.addEventListener("stop", () => this.sendVoice(pieces, startFrame, recorder.mimeType));
      recorder.start();
      this.micButton.textContent = "Finish question";
      this.status.textContent = "Listening to your question...";
    } catch (error) {
      this.status.textContent = `Microphone unavailable: ${error.message}`;
    }
  }

  async sendVoice(pieces, startFrame, mime) {
    if (!this.sessionId || !this.stream || !pieces.length) return;
    const sessionId = this.sessionId;
    try {
      this.status.textContent = "Answering your question...";
      const body = new FormData();
      body.append("session_id", sessionId);
      body.append("language", document.getElementById("langSelect").value || "hi-IN");
      body.append("audio", new Blob(pieces, { type: mime }), mime.includes("mp4") ? "question.mp4" : "question.webm");
      if (startFrame) body.append("frame_start", startFrame, "start.jpg");
      const endFrame = await this.frame();
      if (endFrame) body.append("frame_end", endFrame, "end.jpg");
      const response = await fetch("/api/v1/demo/ask-live", { method: "POST", body });
      if (!response.ok) throw new Error(`Voice question failed (${response.status})`);
      const result = await response.json();
      if (this.sessionId !== sessionId) return;
      if (result.transcript) this.onTranscript(result.transcript);
      if (result.answer) {
        this.caption.textContent = result.answer;
        this.onAnswer(result.answer);
      }
      if (result.audio_base64) this.playAudio(result.audio_base64, result.audio_mime || "audio/mpeg");
      this.status.textContent = "Screen shared. Ask another question when ready.";
    } catch (error) {
      this.status.textContent = error.message;
    }
  }

  stop(notify = true) {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    if (this.recorder && this.recorder.state === "recording") this.recorder.stop();
    this.recorder = null;
    if (this.stream) this.stream.getTracks().forEach(track => track.stop());
    if (this.micStream) this.micStream.getTracks().forEach(track => track.stop());
    this.stream = null;
    this.micStream = null;
    this.sessionId = null;
    this.video.srcObject = null;
    if (this.popWindow) {
      const popup = this.popWindow;
      this.restorePanel();
      popup.close();
    }
    this.panel.hidden = true;
    this.micButton.textContent = "Ask by voice";
    if (this.audio) this.audio.pause();
    this.audio = null;
    if (notify) this.onStop();
  }
}

window.BrowserScreenTutor = BrowserScreenTutor;
