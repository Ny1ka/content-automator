const { contextBridge, ipcRenderer } = require('electron/renderer');

contextBridge.exposeInMainWorld('caHost', {
  daemonInfo: () => ipcRenderer.invoke('ca:daemonInfo'),
  resolveStatus: () => ipcRenderer.invoke('ca:resolveStatus'),
});
