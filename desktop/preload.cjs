const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('aionDesktop', {
  isDesktop: true,
  login: provider => ipcRenderer.invoke('aion:login', provider),
  setDirty: dirty => ipcRenderer.send('aion:dirty', !!dirty),
});
