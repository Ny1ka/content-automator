const { contextBridge, ipcRenderer } = require('electron/renderer');

contextBridge.exposeInMainWorld('caHost', {
  daemonInfo: () => ipcRenderer.invoke('ca:daemonInfo'),
  resolveStatus: () => ipcRenderer.invoke('ca:resolveStatus'),
  chooseFolder: (defaultPath) => ipcRenderer.invoke('ca:chooseFolder', typeof defaultPath === 'string' ? defaultPath : undefined),
  chooseFile: (defaultPath) => ipcRenderer.invoke('ca:chooseFile', typeof defaultPath === 'string' ? defaultPath : undefined),
});
