/** Safe contextBridge exposing only explicit overlay IPC actions. */

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("hunarverseDesktop", {
  listCaptureSources: () => ipcRenderer.invoke("sources:list"),
  captureSourceFrame: (sourceId) => ipcRenderer.invoke("sources:capture", sourceId),
  setExpanded: (expanded) => ipcRenderer.invoke("window:toggle-expand", expanded),
  updateAnnotations: (anns) => ipcRenderer.invoke("annotations:update", anns),
  clearAnnotations: () => ipcRenderer.invoke("annotations:clear"),
  getLaunchBinding: () => ipcRenderer.invoke("session:get-launch-binding"),
  getOverlayRect: () => ipcRenderer.invoke("window:get-overlay-rect"),
  onSessionRefresh: (cb) => ipcRenderer.on("session:refresh", cb),
  quit: () => ipcRenderer.invoke("window:quit"),
  onShortcutPTT: (cb) => ipcRenderer.on("shortcut:ptt", cb),
  onShortcutMute: (cb) => ipcRenderer.on("shortcut:mute", cb),
});

contextBridge.exposeInMainWorld("hunarverseAnnotations", {
  onUpdate: (cb) => ipcRenderer.on("annotations:render", cb),
});
