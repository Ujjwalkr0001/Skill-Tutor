/**
 * HunarVerse AI — Electron always-on-top floating desktop companion.
 * Provides global shortcuts, position persistence, non-focus-stealing overlay,
 * and native desktopCapturer window selection excluding the overlay itself.
 */

const { app, BrowserWindow, desktopCapturer, globalShortcut, ipcMain, screen, shell } = require("electron");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const os = require("os");
const path = require("path");
const { spawn } = require("child_process");
const readline = require("readline");
const { getApiBaseUrl } = require("./api-config");
const {
  getCachedOcrWords,
  setCachedOcrWords,
  snapLabelToOcrWords,
} = require("./ocr-snapper");

const SNAP_MAX_BODY_BYTES = 4 * 1024 * 1024;
let _ocrInFlight = false;

function resolveWinOcrScriptPath() {
  const unpacked = path.join(process.resourcesPath || "", "app.asar.unpacked", "win-ocr.ps1");
  if (fs.existsSync(unpacked)) return unpacked;
  return path.join(__dirname, "win-ocr.ps1");
}

function runLocalWinOcr(imageBase64, frameHash) {
  return new Promise((resolve, reject) => {
    const cached = getCachedOcrWords(frameHash);
    if (cached) {
      return resolve({ words: cached, cached: true, ms: 0 });
    }
    if (_ocrInFlight) {
      return resolve({ words: [], cached: false, skipped: "ocr_busy", ms: 0 });
    }
    _ocrInFlight = true;
    const t0 = Date.now();
    const cleaned = String(imageBase64 || "").replace(/^data:image\/[a-zA-Z0-9+.-]+;base64,/, "");
    let imgBuf = Buffer.from(cleaned, "base64");
    const tmpFile = path.join(
      os.tmpdir(),
      `hv-ocr-${crypto.randomBytes(6).toString("hex")}.jpg`
    );
    const cleanup = () => {
      imgBuf = null;
      _ocrInFlight = false;
      try { fs.unlinkSync(tmpFile); } catch {}
    };
    try {
      fs.writeFileSync(tmpFile, imgBuf);
      imgBuf = null;
    } catch (err) {
      cleanup();
      return reject(err);
    }
    const ps = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", resolveWinOcrScriptPath(), "-ImagePath", tmpFile],
      { windowsHide: true }
    );
    const chunks = [];
    const errChunks = [];
    const killTimer = setTimeout(() => {
      try { ps.kill(); } catch {}
    }, 6000);
    ps.stdout.on("data", (d) => chunks.push(d));
    ps.stderr.on("data", (d) => errChunks.push(d));
    ps.on("error", (err) => {
      clearTimeout(killTimer);
      cleanup();
      reject(err);
    });
    ps.on("close", (code) => {
      clearTimeout(killTimer);
      const ms = Date.now() - t0;
      const outStr = Buffer.concat(chunks).toString("utf8").trim();
      const errStr = Buffer.concat(errChunks).toString("utf8").trim();
      cleanup();
      if (code !== 0) {
        return reject(new Error(errStr || `winocr_exit_${code}`));
      }
      try {
        const parsed = JSON.parse(outStr || "[]");
        const words = Array.isArray(parsed) ? parsed : (parsed ? [parsed] : []);
        setCachedOcrWords(frameHash, words);
        resolve({ words, cached: false, ms });
      } catch (parseErr) {
        reject(parseErr);
      }
    });
  });
}

const PROTOCOL_SCHEME = "hunarverse";

function parseProtocolLaunchArg(argv = []) {
  for (const arg of argv) {
    if (typeof arg !== "string" || !arg.toLowerCase().startsWith(`${PROTOCOL_SCHEME}://`)) continue;
    try {
      const parsed = new URL(arg);
      if (parsed.protocol !== `${PROTOCOL_SCHEME}:`) continue;
      if (parsed.hostname === "launch") {
        const mode = (parsed.searchParams.get("mode") || "annotation-only").toLowerCase();
        return { matched: true, annotationOnly: mode === "annotation-only" };
      }
    } catch {
      return { matched: false, annotationOnly: false };
    }
  }
  return { matched: false, annotationOnly: false };
}

const _coldProto = parseProtocolLaunchArg(process.argv);
const _EXPLICIT_STANDALONE =
  process.env.HUNARVERSE_STANDALONE === "1" ||
  process.argv.includes("--standalone") ||
  (_coldProto.matched && !_coldProto.annotationOnly);
// Packaged NSIS installer defaults to ANNOTATION_ONLY so finish-page / shortcut
// launches NEVER open a duplicate standalone tutor console alongside the website.
const ANNOTATION_ONLY =
  process.env.HUNARVERSE_ANNOTATION_ONLY === "1" ||
  process.argv.includes("--annotation-only") ||
  (_coldProto.matched && _coldProto.annotationOnly) ||
  (app.isPackaged && !_EXPLICIT_STANDALONE);
const BRIDGE_PORT = Number(process.env.HV_BRIDGE_PORT || 47831);
const ALLOWED_ORIGINS = new Set([
  "http://127.0.0.1:8000",
  "http://localhost:8000",
  "https://skill-tutor.onrender.com",
  ...(process.env.HV_ALLOWED_ORIGIN ? [process.env.HV_ALLOWED_ORIGIN.trim()] : []),
]);

let bridgeServer = null;
let bridgeSessionId = null;
let bridgeToken = null;

const STATE_FILE = path.join(app.getPath("userData"), "hunarverse-overlay-state.json");
const COMPACT_SIZE = { width: 340, height: 84 };
const EXPANDED_SIZE = { width: 390, height: 560 };

let overlayWindow = null;
let annotationWindow = null;
let foregroundObserver = null;
let lastExternalForegroundTitle = "";
let lastExternalForegroundHandle = "";
let lastResolvedSourceId = "";
let foregroundObserverError = "";

function startForegroundObserver() {
  if (process.platform !== "win32") return;
  const script = path.join(__dirname, "foreground-window.ps1");
  foregroundObserver = spawn("powershell.exe", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script], {
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  readline.createInterface({input: foregroundObserver.stdout}).on("line", line => {
    try {
      const active = JSON.parse(line);
      const title = String(active.title || "").trim();
      if (title && !isTutorOwnedSource({name: title})) {
        lastExternalForegroundTitle = title;
        lastExternalForegroundHandle = String(active.handle || "");
      }
    } catch (error) {
      console.warn("[FOREGROUND OBSERVER] invalid event", error);
    }
  });
  foregroundObserver.stderr.on("data", chunk => {
    foregroundObserverError = String(chunk).trim();
    console.warn("[FOREGROUND OBSERVER]", foregroundObserverError);
  });
  foregroundObserver.on("error", error => {
    foregroundObserverError = String(error);
    console.warn("[FOREGROUND OBSERVER]", error);
  });
  foregroundObserver.on("exit", code => {
    foregroundObserverError = `exited code=${code}`;
    console.warn(`[FOREGROUND OBSERVER] ${foregroundObserverError}`);
  });
}

function isTutorOwnedSource(source) {
  const name = String(source?.name || "").trim().toLowerCase();
  return name.includes("hunarverse") || name.includes("lesson console") || name.includes("lesson-console");
}

function displayForSource(source) {
  const displayId = String(source?.display_id || "");
  return screen.getAllDisplays().find((display) => String(display.id) === displayId) || screen.getPrimaryDisplay();
}

function captureGeometry(source, display, captureWidth, captureHeight) {
  return {
    display_id: String(source?.display_id || display.id),
    scale_factor: Number(display.scaleFactor || 1),
    origin: { x: Number(display.bounds.x), y: Number(display.bounds.y) },
    display_size: { width: Number(display.bounds.width), height: Number(display.bounds.height) },
    capture_size: { width: Number(captureWidth), height: Number(captureHeight) },
    source_type: "window",
  };
}

function createAnnotationWindow() {
  const display = screen.getPrimaryDisplay();
  const { x, y, width, height } = display.bounds;
  annotationWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    focusable: false,
    skipTaskbar: true,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  annotationWindow.setAlwaysOnTop(true, "floating");
  annotationWindow.setIgnoreMouseEvents(true, { forward: true });
  annotationWindow.loadFile(path.join(__dirname, "annotation-overlay.html"));
  annotationWindow.on("closed", () => {
    annotationWindow = null;
  });
}

function loadWindowState() {
  try {
    return JSON.parse(fs.readFileSync(STATE_FILE, "utf8"));
  } catch {
    return { x: 40, y: 40, expanded: true };
  }
}

function saveWindowState(win, expanded) {
  if (!win || win.isDestroyed()) return;
  const [x, y] = win.getPosition();
  try {
    fs.writeFileSync(STATE_FILE, JSON.stringify({ x, y, expanded }), "utf8");
  } catch {
    // Non-fatal persistence error
  }
}

function createOverlayWindow() {
  const saved = loadWindowState();
  const size = saved.expanded ? EXPANDED_SIZE : COMPACT_SIZE;

  overlayWindow = new BrowserWindow({
    width: size.width,
    height: size.height,
    x: saved.x,
    y: saved.y,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    resizable: false,
    hasShadow: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  overlayWindow.setAlwaysOnTop(true, "screen-saver");
  overlayWindow.loadFile(path.join(__dirname, "overlay.html"));

  overlayWindow.on("moved", () => {
    const [, h] = overlayWindow.getSize();
    saveWindowState(overlayWindow, h > COMPACT_SIZE.height + 20);
  });

  overlayWindow.on("closed", () => {
    overlayWindow = null;
    if (annotationWindow && !annotationWindow.isDestroyed()) annotationWindow.close();
  });
}

function registerShortcuts() {
  const send = (channel) => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.webContents.send(channel);
    }
  };

  globalShortcut.register("CommandOrControl+Shift+Space", () => {
    send("shortcut:ptt");
  });
  globalShortcut.register("CommandOrControl+Shift+H", () => {
    if (!overlayWindow) return;
    if (overlayWindow.isVisible()) overlayWindow.hide();
    else {
      if (overlayWindow.isMinimized()) overlayWindow.restore();
      overlayWindow.setAlwaysOnTop(true, "screen-saver");
      overlayWindow.show();
      overlayWindow.focus();
    }
  });
  globalShortcut.register("CommandOrControl+Shift+M", () => {
    send("shortcut:mute");
  });
}

ipcMain.handle("sources:list", async () => {
  const sources = await desktopCapturer.getSources({
    types: ["window"],
    thumbnailSize: { width: 1, height: 1 },
  });
  // Only external windows are valid grounding sources. A whole-screen source
  // cannot exclude the tutor overlay or lesson console, so it is not offered.
  return sources
    .filter((s) => !isTutorOwnedSource(s))
    .map((s) => ({ id: s.id, name: s.name, source_type: "window" }));
});

ipcMain.handle("sources:resolve", async () => {
  const catalog = await desktopCapturer.getSources({types: ["window"], thumbnailSize: {width: 1, height: 1}});
  const sources = catalog.filter(source => !isTutorOwnedSource(source));
  const handleMatch = sources.find(source => source.id.match(/^window:(\d+):/)?.[1] === lastExternalForegroundHandle);
  const titleMatch = sources.find(source => source.name.trim().toLowerCase() === lastExternalForegroundTitle.toLowerCase());
  const remembered = sources.find(source => source.id === lastResolvedSourceId);
  const active = handleMatch || titleMatch || remembered;
  if (active) lastResolvedSourceId = active.id;
  return {
    id: active?.id || null,
    name: active?.name || "",
    foreground_title: lastExternalForegroundTitle,
    foreground_handle: lastExternalForegroundHandle,
    observer_error: foregroundObserverError,
    reason: handleMatch ? "foreground_handle_match" : titleMatch ? "foreground_title_match" : remembered ? "last_valid_source_retained" : "foreground_window_not_in_capture_catalog",
    candidates: catalog.map(source => ({
      id: source.id,
      title: source.name,
      reason: isTutorOwnedSource(source) ? "tutor_owned" : source.id.match(/^window:(\d+):/)?.[1] === lastExternalForegroundHandle ? "foreground_handle_match" : source.name.trim().toLowerCase() === lastExternalForegroundTitle.toLowerCase() ? "foreground_title_match" : source.id === lastResolvedSourceId ? "last_valid_source" : "not_foreground",
    })),
  };
});

ipcMain.handle("sources:capture", async (_event, sourceId) => {
  const catalog = await desktopCapturer.getSources({
    types: ["window"],
    thumbnailSize: { width: 1, height: 1 },
    fetchWindowIcons: false,
  });
  const catalogTarget = catalog.find((s) => s.id === sourceId && !isTutorOwnedSource(s));
  if (!catalogTarget) return null;
  // Capture at the selected display's native resolution (capped at 1920px wide).
  const disp = displayForSource(catalogTarget);
  const scale = disp.scaleFactor || 1;
  const nativeW = Math.round(disp.bounds.width * scale);
  const targetW = Math.min(1920, nativeW);
  const targetH = Math.round(targetW * (disp.bounds.height / Math.max(1, disp.bounds.width)));
  const sources = await desktopCapturer.getSources({
    types: ["window"],
    thumbnailSize: { width: targetW, height: targetH },
    fetchWindowIcons: false,
  });
  const target = sources.find((s) => s.id === sourceId && !isTutorOwnedSource(s));
  if (!target || target.thumbnail.isEmpty()) {
    return null;
  }
  return target.thumbnail.toJPEG(82);
});

ipcMain.handle("sources:geometry", async (_event, sourceId) => {
  const sources = await desktopCapturer.getSources({
    types: ["window"],
    thumbnailSize: { width: 1, height: 1 },
    fetchWindowIcons: false,
  });
  const source = sources.find((s) => s.id === sourceId && !isTutorOwnedSource(s));
  if (!source) return null;
  const display = displayForSource(source);
  const scale = Number(display.scaleFactor || 1);
  const captureWidth = Math.min(1920, Math.round(display.bounds.width * scale));
  const captureHeight = Math.round(captureWidth * (display.bounds.height / Math.max(1, display.bounds.width)));
  return captureGeometry(source, display, captureWidth, captureHeight);
});

ipcMain.handle("window:toggle-expand", (_event, expanded) => {
  if (!overlayWindow) return;
  const size = expanded ? EXPANDED_SIZE : COMPACT_SIZE;
  overlayWindow.setSize(size.width, size.height, true);
  saveWindowState(overlayWindow, expanded);
});

function renderNativeAnnotations(annotations = []) {
  const list = Array.isArray(annotations) ? annotations : [];
  if (!annotationWindow || annotationWindow.isDestroyed()) return false;
  const geometry = list.find((item) => item?.capture_geometry)?.capture_geometry;
  if (geometry?.display_id) {
    const display = screen.getAllDisplays().find((item) => String(item.id) === String(geometry.display_id));
    if (display) annotationWindow.setBounds(display.bounds);
  }
  if (list.length > 0) {
    annotationWindow.setAlwaysOnTop(true, "floating");
    annotationWindow.showInactive();
  }
  annotationWindow.webContents.send("annotations:render", list);
  return true;
}

function validateBridgeAnnotations(rawList) {
  if (!Array.isArray(rawList)) return null;
  const out = [];
  for (const item of rawList.slice(0, 12)) {
    const nb = item?.normalized_box;
    if (!nb) continue;
    const nx1 = Number(nb.nx1);
    const ny1 = Number(nb.ny1);
    const nx2 = Number(nb.nx2);
    const ny2 = Number(nb.ny2);
    if (
      !Number.isFinite(nx1) || !Number.isFinite(ny1) ||
      !Number.isFinite(nx2) || !Number.isFinite(ny2) ||
      nx1 < 0 || ny1 < 0 || nx2 > 1 || ny2 > 1 ||
      nx2 <= nx1 || ny2 <= ny1
    ) {
      continue;
    }
    const label = String(item.badge_label || item.visual_style?.badgeLabel || "TARGET").slice(0, 24);
    const displayId = item.display_id || item.capture_geometry?.display_id || null;
    const display = displayId
      ? screen.getAllDisplays().find((d) => String(d.id) === String(displayId))
      : screen.getPrimaryDisplay();
    out.push({
      annotation_type: "HIGHLIGHT",
      badge_label: label,
      normalized_box: { nx1, ny1, nx2, ny2 },
      capture_geometry: display
        ? {
            display_id: String(display.id),
            scale_factor: Number(display.scaleFactor || 1),
            origin: { x: Number(display.bounds.x), y: Number(display.bounds.y) },
            display_size: { width: Number(display.bounds.width), height: Number(display.bounds.height) },
          }
        : undefined,
      visual_style: {
        stroke: String(item.visual_style?.stroke || "#38bdf8"),
        fill: String(item.visual_style?.fill || "rgba(56, 189, 248, 0.20)"),
        strokeWidth: Math.min(6, Math.max(2, Number(item.visual_style?.strokeWidth || 3))),
        badgeLabel: label,
      },
    });
  }
  return out;
}

function readJsonBody(req, maxBytes = 65536) {
  return new Promise((resolve, reject) => {
    let size = 0;
    const chunks = [];
    req.on("data", (chunk) => {
      size += chunk.length;
      if (size > maxBytes) {
        reject(new Error("payload_too_large"));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on("end", () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}"));
      } catch {
        reject(new Error("invalid_json"));
      }
    });
    req.on("error", reject);
  });
}

function startAnnotationBridge() {
  if (bridgeServer) return;
  bridgeServer = http.createServer(async (req, res) => {
    const origin = String(req.headers.origin || "").trim();
    if (origin && !ALLOWED_ORIGINS.has(origin)) {
      res.writeHead(403, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ ok: false, error: "origin_not_allowed" }));
      return;
    }
    const corsHeaders = origin
      ? {
          "Access-Control-Allow-Origin": origin,
          "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
          "Access-Control-Allow-Headers": "Content-Type,X-HV-Bridge-Token",
          Vary: "Origin",
        }
      : {};
    if (req.method === "OPTIONS") {
      res.writeHead(204, corsHeaders);
      res.end();
      return;
    }
    const send = (code, payload) => {
      res.writeHead(code, { "Content-Type": "application/json", ...corsHeaders });
      res.end(JSON.stringify(payload));
    };
    const urlPath = (req.url || "").split("?")[0];
    try {
      if (req.method === "GET" && urlPath === "/health") {
        const primary = screen.getPrimaryDisplay();
        const displays = screen.getAllDisplays().map((d) => ({
          id: String(d.id),
          bounds: d.bounds,
          scaleFactor: Number(d.scaleFactor || 1),
          primary: String(d.id) === String(primary.id),
        }));
        return send(200, {
          ok: true,
          app: "hunarverse-annotation-helper",
          version: app.getVersion(),
          mode: ANNOTATION_ONLY ? "annotation_only" : "standalone",
          displays,
        });
      }
      if (req.method === "POST" && urlPath === "/pair") {
        const body = await readJsonBody(req);
        const sid = String(body.session_id || "").trim();
        if (!sid) return send(400, { ok: false, error: "session_id_required" });
        bridgeSessionId = sid;
        bridgeToken = crypto.randomBytes(24).toString("hex");
        renderNativeAnnotations([]);
        console.log(`[ANNOTATION BRIDGE] paired session=${sid} mode=${ANNOTATION_ONLY ? "annotation_only" : "standalone"}`);
        return send(200, { ok: true, session_id: sid, bridge_token: bridgeToken });
      }
      const reqToken = String(req.headers["x-hv-bridge-token"] || "");
      const bodyLimit = urlPath === "/annotations/snap-and-render" ? SNAP_MAX_BODY_BYTES : 65536;
      const body = req.method === "POST" ? await readJsonBody(req, bodyLimit) : {};
      const sid = String(body.session_id || "").trim();
      if (!bridgeToken || !reqToken || reqToken !== bridgeToken || sid !== bridgeSessionId) {
        return send(401, { ok: false, error: "invalid_bridge_token_or_session" });
      }
      if (req.method === "POST" && urlPath === "/annotations/snap-and-render") {
        const rawAnns = Array.isArray(body.annotations) ? body.annotations.slice(0, 8) : [];
        if (!rawAnns.length) {
          renderNativeAnnotations([]);
          return send(200, { ok: true, count: 0, results: [] });
        }
        const frameHash = String(body.frame_hash || "").trim().slice(0, 64);
        let frameB64 = typeof body.frame_base64 === "string" ? body.frame_base64 : "";
        let ocrRes = { words: [], cached: false, ms: 0, skipped: "no_frame" };
        if ((frameB64 || getCachedOcrWords(frameHash)) && process.platform === "win32") {
          try {
            ocrRes = await runLocalWinOcr(frameB64, frameHash);
          } catch (ocrErr) {
            console.warn("[WINOCR SNAP ERROR]", ocrErr?.message || ocrErr);
            ocrRes = { words: [], cached: false, ms: 0, skipped: "ocr_error" };
          } finally {
            frameB64 = "";
          }
        }
        const snappedList = [];
        const results = [];
        for (const item of rawAnns) {
          const label = String(item?.badge_label || item?.visual_style?.badgeLabel || "").trim();
          const hintBox = item?.normalized_box || null;
          const snap = ocrRes.words.length
            ? snapLabelToOcrWords(label, ocrRes.words, hintBox)
            : { snapped: false, reason: ocrRes.skipped || "no_ocr_words", box: null, match_count: 0 };
          if (snap.snapped && snap.box) {
            snappedList.push({
              ...item,
              normalized_box: snap.box,
            });
            results.push({ label, snapped: true, source: "local_winocr", reason: snap.reason, normalized_box: snap.box });
          } else if (hintBox && (snap.reason === "no_exact_ocr_match" || snap.reason === "no_ocr_words" || snap.reason === "no_frame" || snap.reason === "ocr_busy" || snap.reason === "ocr_error")) {
            // Honest visual fallback for icon-only or OCR-unavailable targets.
            snappedList.push(item);
            results.push({ label, snapped: false, source: "gemma_fallback", reason: snap.reason, normalized_box: hintBox });
          } else {
            // Ambiguous duplicate or empty label -> abstain honestly instead of drawing wrong box.
            results.push({ label, snapped: false, source: "abstained", reason: snap.reason, normalized_box: null });
          }
        }
        const valid = validateBridgeAnnotations(snappedList) || [];
        const rendered = renderNativeAnnotations(valid);
        console.log(
          `[ANNOTATION BRIDGE:SNAP] count=${valid.length} ocr_words=${ocrRes.words.length} cached=${Boolean(ocrRes.cached)} ocr_ms=${ocrRes.ms}`
        );
        return send(200, {
          ok: rendered,
          count: valid.length,
          ocr_cached: Boolean(ocrRes.cached),
          ocr_ms: ocrRes.ms,
          results,
        });
      }
      if (req.method === "POST" && urlPath === "/annotations/render") {
        const valid = validateBridgeAnnotations(body.annotations);
        if (valid === null) return send(400, { ok: false, error: "invalid_annotations_schema" });
        const rendered = renderNativeAnnotations(valid);
        console.log(`[ANNOTATION BRIDGE] rendered count=${valid.length} ok=${rendered}`);
        return send(200, { ok: rendered, count: valid.length });
      }
      if (req.method === "POST" && urlPath === "/annotations/clear") {
        renderNativeAnnotations([]);
        return send(200, { ok: true, count: 0 });
      }
      return send(404, { ok: false, error: "not_found" });
    } catch (err) {
      return send(400, { ok: false, error: err?.message || "bridge_error" });
    }
  });
  bridgeServer.on("error", (err) => {
    console.warn("[ANNOTATION BRIDGE] listen error:", err.message);
  });
  bridgeServer.listen(BRIDGE_PORT, "127.0.0.1", () => {
    console.log(`[ANNOTATION BRIDGE] listening on http://127.0.0.1:${BRIDGE_PORT} mode=${ANNOTATION_ONLY ? "annotation_only" : "standalone"}`);
  });
}

ipcMain.handle("annotations:update", (_event, annotations) => {
  const list = annotations || [];
  console.log("[ANNOTATION OVERLAY] update received:", JSON.stringify(list));
  renderNativeAnnotations(list);
});

ipcMain.handle("annotations:clear", () => {
  console.log("[ANNOTATION OVERLAY] cleared");
  if (annotationWindow && !annotationWindow.isDestroyed()) {
    annotationWindow.webContents.send("annotations:render", []);
  }
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

// Allow hands-free auto-speak on lesson bind & voice turns without requiring a click inside Electron
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");

app.on("second-instance", (_event, commandLine) => {
  const proto = parseProtocolLaunchArg(commandLine);
  if (ANNOTATION_ONLY || (proto.matched && proto.annotationOnly)) {
    if (!annotationWindow || annotationWindow.isDestroyed()) createAnnotationWindow();
    if (!bridgeServer) startAnnotationBridge();
    return;
  }
  if (!overlayWindow || overlayWindow.isDestroyed()) createOverlayWindow();
  if (overlayWindow.isMinimized()) overlayWindow.restore();
  overlayWindow.setAlwaysOnTop(true, "screen-saver");
  overlayWindow.show();
  overlayWindow.focus();
  overlayWindow.webContents.send("session:refresh");
});

ipcMain.handle("session:get-launch-binding", () => ({
  sessionId: process.env.HUNARVERSE_SESSION_ID || null,
  bindingToken: process.env.HUNARVERSE_BIND_TOKEN || null,
}));

ipcMain.handle("window:get-overlay-rect", () => {
  if (!overlayWindow || overlayWindow.isDestroyed()) return null;
  const disp = screen.getPrimaryDisplay().bounds;
  const wb = overlayWindow.getBounds();
  const dw = Math.max(1, disp.width);
  const dh = Math.max(1, disp.height);
  const nx1 = Math.max(0, Math.min(1, (wb.x - disp.x) / dw));
  const ny1 = Math.max(0, Math.min(1, (wb.y - disp.y) / dh));
  const nx2 = Math.max(0, Math.min(1, (wb.x - disp.x + wb.width) / dw));
  const ny2 = Math.max(0, Math.min(1, (wb.y - disp.y + wb.height) / dh));
  return [
    Number(nx1.toFixed(4)),
    Number(ny1.toFixed(4)),
    Number(nx2.toFixed(4)),
    Number(ny2.toFixed(4)),
  ];
});

ipcMain.handle("window:open-console", () => {
  return shell.openExternal(`${getApiBaseUrl()}/checkpoint3`);
});

ipcMain.handle("window:quit", () => {
  app.quit();
});

app.whenReady().then(() => {
  if (process.defaultApp && process.argv.length >= 2) {
    app.setAsDefaultProtocolClient(PROTOCOL_SCHEME, process.execPath, [path.resolve(process.argv[1])]);
  } else {
    app.setAsDefaultProtocolClient(PROTOCOL_SCHEME);
  }
  createAnnotationWindow();
  startAnnotationBridge();
  if (!ANNOTATION_ONLY) {
    startForegroundObserver();
    createOverlayWindow();
    registerShortcuts();
  } else {
    console.log("[ELECTRON] Started in ANNOTATION_ONLY mode (no tutor console, mic, OCR, STT, TTS, or LLM)");
  }
});

app.on("will-quit", () => {
  if (bridgeServer) {
    bridgeServer.close();
    bridgeServer = null;
  }
  if (foregroundObserver && !foregroundObserver.killed) foregroundObserver.kill();
  globalShortcut.unregisterAll();
});

app.on("window-all-closed", () => {
  app.quit();
});
