const { contextBridge, ipcRenderer, webUtils } = require('electron/renderer');

contextBridge.exposeInMainWorld('caHost', {
  daemonInfo: () => ipcRenderer.invoke('ca:daemonInfo'),
  resolveStatus: () => ipcRenderer.invoke('ca:resolveStatus'),
  chooseFolder: (defaultPath) => ipcRenderer.invoke('ca:chooseFolder', typeof defaultPath === 'string' ? defaultPath : undefined),
  chooseFile: (defaultPath) => ipcRenderer.invoke('ca:chooseFile', typeof defaultPath === 'string' ? defaultPath : undefined),
  chooseFootage: (defaultPath) => ipcRenderer.invoke('ca:chooseFootage', typeof defaultPath === 'string' ? defaultPath : undefined),
  // The page is a file itself, so it can play one. Only videos: the path is shown to a <video>, never opened.
  videoUrl: async (file) => {
    if (typeof file !== 'string' || !/^\/.+\.(mp4|mov|m4v|webm)$/i.test(file)) throw new Error("that isn't a video");
    return 'file://' + file.split('/').map(encodeURIComponent).join('/');
  },
  // A dropped file's path (New edit's drop zones). Older Electron without webUtils: '' (the picker still works).
  pathForFile: (file) => {
    try {
      return webUtils && typeof webUtils.getPathForFile === 'function' ? webUtils.getPathForFile(file) : '';
    } catch {
      return '';
    }
  },
});
