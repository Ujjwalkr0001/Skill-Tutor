const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function button() {
  return { textContent: "", hidden: false, classList: { toggle() {} } };
}

const requests = [];
const browserSpoken = [];
let micRequests = 0;
let speechFailure = false;
let now = 0;
const micStream = { getTracks: () => [{ stop() {} }] };
const screenStream = {
  getTracks: () => [{ stop() {} }],
  getVideoTracks: () => [{ addEventListener() {} }],
};
const panel = {
  parentNode: { append() {} },
  dataset: {},
  classList: { add() {}, remove() {} },
  hidden: true,
};
const video = {
  readyState: 2,
  videoWidth: 1280,
  videoHeight: 720,
  play: async () => {},
};
const context = {
  window: { speechSynthesis: { speak: utterance => browserSpoken.push(utterance.text), cancel() {} } },
  SpeechSynthesisUtterance: class { constructor(text) { this.text = text; } },
  AbortController,
  document: {
    createElement: () => ({
      getContext: () => ({ drawImage() {} }),
      toBlob: callback => callback(new Blob(["frame"], { type: "image/jpeg" })),
    }),
    getElementById: () => ({ value: "hi-IN" }),
  },
  navigator: { mediaDevices: { getUserMedia: async () => { micRequests++; return micStream; } } },
  AudioContext: class {
    constructor() { this.destination = {}; }
    createMediaStreamSource() { return { connect() {} }; }
    createScriptProcessor() { return { connect() {}, disconnect() {} }; }
    createGain() { return { gain: {}, connect() {} }; }
    async resume() {}
    async close() {}
  },
  MediaRecorder: class {
    constructor() { this.mimeType = "audio/webm;codecs=opus"; this.state = "inactive"; }
    start() { this.state = "recording"; }
    stop() {
      this.state = "inactive";
      this.ondataavailable({ data: new Blob([new Uint8Array(2000)]) });
      this.onstop();
    }
  },
  Blob,
  FormData,
  performance: { now: () => now },
  setInterval: () => 1,
  clearInterval() {},
  setTimeout: () => 1,
  clearTimeout() {},
  fetch: async (url, options) => {
    requests.push({ url, options });
    if (speechFailure && url === "/api/v1/demo/speak") return { ok: false, status: 502 };
    return { ok: true, json: async () => ({ transcript: "Question", answer: "Answer" }) };
  },
};
vm.runInNewContext(
  fs.readFileSync("backend/app/modules/m12_checkpoint3/browser_screen_tutor.js", "utf8"),
  context,
);

(async () => {
  const tutor = new context.window.BrowserScreenTutor({
    panel,
    video,
    status: { textContent: "" },
    caption: { textContent: "" },
    detail: { textContent: "" },
    stepTitle: { textContent: "" },
    wave: { children: Array.from({ length: 12 }, () => ({ style: {} })) },
    micButton: button(),
    pauseButton: button(),
    stopSpeakingButton: button(),
    nextButton: button(),
    endButton: button(),
    popButton: button(),
    onTranscript() {},
    onAnswer() {},
    onAction() {},
    onMuteChange() {},
    onPauseChange() {},
    onStop() {},
  });
  await tutor.start(screenStream, "session-1", {
    session_id: "session-1", current_step_id: "step-1", current_step_index: 1,
    total_steps: 2, lesson_title: "Lesson", retry_count: 0,
  });
  assert.equal(micRequests, 1, "microphone must start without an Ask button click");
  assert.equal(panel.hidden, false);

  now = 100;
  tutor.processAudio(new Float32Array(2048).fill(0.2));
  now = 1100;
  tutor.processAudio(new Float32Array(2048));
  now = 2100;
  tutor.processAudio(new Float32Array(2048));
  await new Promise(resolve => setTimeout(resolve, 0));

  assert.equal(requests.length, 1, "speech should send automatically after silence");
  assert.equal(requests[0].url, "/api/v1/demo/ask-live");
  assert.equal(requests[0].options.body.get("audio").type, "audio/webm");
  assert.equal(tutor.canvas.width, 800, "screen frames should match the server OCR limit");
  assert.equal(browserSpoken.at(-1), "Answer", "browser must speak an answer without provider audio");
  tutor.stop(false);

  speechFailure = true;
  await tutor.start(screenStream, "session-2", {
    session_id: "session-2", current_step_id: "step-1", current_step_index: 1,
    total_steps: 2, lesson_title: "Lesson", retry_count: 0,
    learner_speech: "First instruction", language: "en-IN",
  });
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(browserSpoken.at(-1), "First instruction", "browser must speak if provider TTS fails");

  context.Audio = class {
    play() { return Promise.reject(new Error("autoplay blocked")); }
    pause() {}
  };
  tutor.playAudio("dGVzdA==", "audio/wav", "Playback fallback", "en-IN");
  await new Promise(resolve => setTimeout(resolve, 0));
  assert.equal(browserSpoken.at(-1), "Playback fallback", "browser must speak if audio playback fails");
  tutor.stop(false);
  process.stdout.write("Browser tutor hands-free flow passed\n");
})().catch(error => { console.error(error); process.exitCode = 1; });
