/**
 * HunarVerse AI — Electron always-on-top floating desktop companion.
 * Provides global shortcuts, position persistence, non-focus-stealing overlay,
 * and native desktopCapturer window selection excluding the overlay itself.
 */

const { app, BrowserWindow, desktopCapturer, globalShortcut, ipcMain, screen, shell } = require("electron");
const fs = require("fs");
const path = require("path");
const { spawn } = require("child_process");
const readline = require("readline");
const { getApiBaseUrl } = require("./api-config");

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

ipcMain.handle("annotations:update", (_event, annotations) => {
  const list = annotations || [];
  console.log("[ANNOTATION OVERLAY] update received:", JSON.stringify(list));
  if (annotationWindow && !annotationWindow.isDestroyed()) {
    const geometry = list.find((item) => item?.capture_geometry)?.capture_geometry;
    if (geometry?.display_id) {
      const display = screen.getAllDisplays().find((item) => String(item.id) === String(geometry.display_id));
      if (display) annotationWindow.setBounds(display.bounds);
    }
    annotationWindow.setAlwaysOnTop(true, "floating");
    annotationWindow.showInactive();
    annotationWindow.webContents.send("annotations:render", list);
  }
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

app.on("second-instance", () => {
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
  startForegroundObserver();
  createOverlayWindow();
  createAnnotationWindow();
  registerShortcuts();
});

app.on("will-quit", () => {
  if (foregroundObserver && !foregroundObserver.killed) foregroundObserver.kill();
  globalShortcut.unregisterAll();
});

app.on("window-all-closed", () => {
  app.quit();
});
