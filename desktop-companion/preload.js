/** Safe contextBridge exposing only explicit overlay IPC actions. */

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("hunarverseDesktop", {
  listCaptureSources: () => ipcRenderer.invoke("sources:list"),
  captureSourceFrame: (sourceId) => ipcRenderer.invoke("sources:capture", sourceId),
  setExpanded: (expanded) => ipcRenderer.invoke("window:toggle-expand", expanded),
  quit: () => ipcRenderer.invoke("window:quit"),
  onShortcutPTT: (cb) => ipcRenderer.on("shortcut:ptt", cb),
  onShortcutMute: (cb) => ipcRenderer.on("shortcut:mute", cb),
});
