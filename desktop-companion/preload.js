/** Safe contextBridge exposing only explicit overlay IPC actions. */

const { contextBridge, ipcRenderer } = require("electron");

function getApiBaseUrl() {
  const url = new URL((process.env.HUNARVERSE_API_BASE_URL || "http://127.0.0.1:8000").trim());
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (url.protocol !== "https:" && !(local && url.protocol === "http:")) {
    throw new Error("HUNARVERSE_API_BASE_URL must use HTTPS for a remote backend");
  }
  if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("HUNARVERSE_API_BASE_URL must be an origin without credentials or a path");
  }
  return url.origin;
}

contextBridge.exposeInMainWorld("hunarverseDesktop", {
  apiBaseUrl: getApiBaseUrl(),
  listCaptureSources: () => ipcRenderer.invoke("sources:list"),
  resolveForegroundSource: () => ipcRenderer.invoke("sources:resolve"),
  captureSourceFrame: (sourceId) => ipcRenderer.invoke("sources:capture", sourceId),
  getCaptureGeometry: (sourceId) => ipcRenderer.invoke("sources:geometry", sourceId),
  setExpanded: (expanded) => ipcRenderer.invoke("window:toggle-expand", expanded),
  updateAnnotations: (anns) => ipcRenderer.invoke("annotations:update", anns),
  clearAnnotations: () => ipcRenderer.invoke("annotations:clear"),
  getLaunchBinding: () => ipcRenderer.invoke("session:get-launch-binding"),
  getOverlayRect: () => ipcRenderer.invoke("window:get-overlay-rect"),
  openConsole: () => ipcRenderer.invoke("window:open-console"),
  onSessionRefresh: (cb) => ipcRenderer.on("session:refresh", cb),
  quit: () => ipcRenderer.invoke("window:quit"),
  onShortcutPTT: (cb) => ipcRenderer.on("shortcut:ptt", cb),
  onShortcutMute: (cb) => ipcRenderer.on("shortcut:mute", cb),
});

contextBridge.exposeInMainWorld("HUNARVERSE_FLAGS", {
  STREAMING_STT: process.env.STREAMING_STT !== "false",
  SPECULATIVE_LLM: process.env.SPECULATIVE_LLM === "true",
  TUTOR_DIAG_TRACE: process.env.TUTOR_DIAG_TRACE === "true",
});

contextBridge.exposeInMainWorld("hunarverseAnnotations", {
  onUpdate: (cb) => ipcRenderer.on("annotations:render", cb),
});
