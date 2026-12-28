const { app, BrowserWindow } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");

app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
app.commandLine.appendSwitch("mute-audio");
const companion = path.resolve(__dirname, "../desktop-companion");

async function measureLive() {
  const origin = process.env.HUNARVERSE_TEST_ORIGIN;
  const sessionId = process.env.HUNARVERSE_TEST_SESSION;
  const win = new BrowserWindow({show: false, webPreferences: {backgroundThrottling: false}});
  await win.loadURL(origin);
  const firstPlaying = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("VAD/playback timed out")), 55000);
    win.webContents.on("console-message", (_event, _level, message) => {
      if (message.startsWith("[TUTOR FIRST PLAYING]")) {
        clearTimeout(timer);
        resolve(Number(message.split(" ").at(-1)));
      }
    });
  });
  await win.webContents.executeJavaScript(`state.sessionId = ${JSON.stringify(sessionId)}; startLiveCall().then(() => true)`);
  const ms = await firstPlaying;
  console.log("VAD speech end to first playing (ms):", ms);
  await win.webContents.executeJavaScript(`
    new Promise((resolve, reject) => {
      const end = performance.now() + 55000;
      const timer = setInterval(() => {
        if (!state.askLiveCount && !state.tutorSpeaking) { clearInterval(timer); resolve(true); }
        else if (performance.now() > end) { clearInterval(timer); reject(new Error("playback timeout")); }
      }, 100);
    })`);
}
if (process.env.HUNARVERSE_TEST_WAV) {
  app.commandLine.appendSwitch("use-fake-device-for-media-stream");
  app.commandLine.appendSwitch("use-fake-ui-for-media-stream");
  app.commandLine.appendSwitch("use-file-for-fake-audio-capture", process.env.HUNARVERSE_TEST_WAV);
}
async function verify() {
  const win = new BrowserWindow({ show: false, webPreferences: { backgroundThrottling: false } });
  const html = fs.readFileSync(path.join(companion, "overlay.html"), "utf8").replace(/<script[^>]*src="overlay.js"[^>]*><\/script>/, "");
  await win.loadURL("data:text/html;charset=utf-8," + encodeURIComponent(html));
  await win.webContents.executeJavaScript(`
    window.hunarverseDesktop = { onShortcutMute() {}, onShortcutPTT() {}, listCaptureSources: async () => [], updateAnnotations() {}, clearAnnotations() {} };
    window.events = [];
    void (window.fetch = async (url, options) => {
      if (url.endsWith("playback-ack")) events.push([options.body.get("seq"), options.body.get("status")]);
      return Response.json({active: false});
    });
  `);
  const source = fs.readFileSync(path.join(companion, "overlay.js"), "utf8");
  await win.webContents.executeJavaScript(`document.body.appendChild(Object.assign(document.createElement("script"), {textContent: ${JSON.stringify(source)}})); void 0;`);
  // Silent PCM exercises Chromium's actual decoder, playing and ended handlers.
  const wav = Buffer.alloc(44 + 3200);
  wav.write("RIFF"); wav.writeUInt32LE(wav.length - 8, 4); wav.write("WAVEfmt ", 8);
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
  wav.writeUInt32LE(16000, 24); wav.writeUInt32LE(32000, 28); wav.writeUInt16LE(2, 32);
  wav.writeUInt16LE(16, 34); wav.write("data", 36); wav.writeUInt32LE(3200, 40);
  const events = await win.webContents.executeJavaScript(`
    (async () => {
      state.active = true;
      playStepQueue([{say:"Practice",next_mode:"WAIT_ACTION"}], "${wav.toString("base64")}", "audio/wav", state.generationId, 7);
      const deadline = performance.now() + 4000;
      while (!state.waitAction && performance.now() < deadline) await new Promise(r => setTimeout(r, 20));
      return {acks: events.slice(), waiting: state.waitAction};
    })()
  `);
  assert.deepEqual(events, {acks: [["1", "playback_started"], ["1", "playback_completed"]], waiting: true});
  console.log("Electron renderer playback, completion and automatic action rearm passed.");
}

app.whenReady().then(process.env.HUNARVERSE_TEST_WAV ? measureLive : verify).then(() => app.exit(0)).catch(err => { console.error(err); app.exit(1); });
