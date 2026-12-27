/**
 * HunarVerse AI — Electron always-on-top floating desktop companion.
 * Provides global shortcuts, position persistence, non-focus-stealing overlay,
 * and native desktopCapturer window selection excluding the overlay itself.
 */

const { app, BrowserWindow, desktopCapturer, globalShortcut, ipcMain, screen } = require("electron");
const fs = require("fs");
const path = require("path");

const STATE_FILE = path.join(app.getPath("userData"), "hunarverse-overlay-state.json");
const COMPACT_SIZE = { width: 380, height: 118 };
const EXPANDED_SIZE = { width: 420, height: 480 };

let overlayWindow = null;
let annotationWindow = null;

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
  annotationWindow.setAlwaysOnTop(true, "screen-saver");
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

  overlayWindow.setAlwaysOnTop(true, "floating");
  overlayWindow.loadFile(path.join(__dirname, "overlay.html"));

  overlayWindow.on("moved", () => {
    const [, h] = overlayWindow.getSize();
    saveWindowState(overlayWindow, h > COMPACT_SIZE.height + 20);
  });

  overlayWindow.on("closed", () => {
    overlayWindow = null;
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
    else overlayWindow.showInactive();
  });
  globalShortcut.register("CommandOrControl+Shift+M", () => {
    send("shortcut:mute");
  });
}

ipcMain.handle("sources:list", async () => {
  const sources = await desktopCapturer.getSources({
    types: ["window", "screen"],
    thumbnailSize: { width: 1, height: 1 },
  });
  // Exclude HunarVerse's own overlay window to prevent recursive analysis
  return sources
    .filter((s) => !s.name.toLowerCase().includes("hunarverse"))
    .map((s) => ({ id: s.id, name: s.name }));
});

ipcMain.handle("sources:capture", async (_event, sourceId) => {
  // Capture at native primary display resolution (capped at 1920px wide) for crisp OCR
  const disp = screen.getPrimaryDisplay();
  const scale = disp.scaleFactor || 1;
  const nativeW = Math.round(disp.bounds.width * scale);
  const targetW = Math.min(1920, nativeW);
  const targetH = Math.round(targetW * (disp.bounds.height / Math.max(1, disp.bounds.width)));
  const sources = await desktopCapturer.getSources({
    types: ["window", "screen"],
    thumbnailSize: { width: targetW, height: targetH },
    fetchWindowIcons: false,
  });
  const target = sources.find((s) => s.id === sourceId);
  if (!target || target.thumbnail.isEmpty()) {
    return null;
  }
  return target.thumbnail.toJPEG(82);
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
    annotationWindow.setAlwaysOnTop(true, "screen-saver");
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
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    if (overlayWindow.isMinimized()) overlayWindow.restore();
    overlayWindow.showInactive();
    overlayWindow.webContents.send("session:refresh");
  }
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

ipcMain.handle("window:quit", () => {
  app.quit();
});

app.whenReady().then(() => {
  createOverlayWindow();
  createAnnotationWindow();
  registerShortcuts();
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
});

app.on("window-all-closed", () => {
  app.quit();
});
