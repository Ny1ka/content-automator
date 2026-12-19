const { contextBridge, ipcRenderer } = require('electron/renderer');

contextBridge.exposeInMainWorld('ca', {
  probe: () => ipcRenderer.invoke('ca:probe'),
  pingDaemonViaMain: (url) => ipcRenderer.invoke('ca:pingDaemon', url),
});
