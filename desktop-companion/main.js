/**
 * HunarVerse AI — Electron always-on-top floating desktop companion.
 * Provides global shortcuts, position persistence, non-focus-stealing overlay,
 * and native desktopCapturer window selection excluding the overlay itself.
 */

const { app, BrowserWindow, desktopCapturer, globalShortcut, ipcMain } = require("electron");
const fs = require("fs");
const path = require("path");

const STATE_FILE = path.join(app.getPath("userData"), "hunarverse-overlay-state.json");
const COMPACT_SIZE = { width: 380, height: 118 };
const EXPANDED_SIZE = { width: 420, height: 480 };

let overlayWindow = null;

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
  const sources = await desktopCapturer.getSources({
    types: ["window", "screen"],
    thumbnailSize: { width: 1440, height: 900 },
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

ipcMain.handle("window:quit", () => {
  app.quit();
});

app.whenReady().then(() => {
  createOverlayWindow();
  registerShortcuts();
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
});

app.on("window-all-closed", () => {
  app.quit();
});
