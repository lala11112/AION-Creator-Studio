const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('aionDesktop', {
  isDesktop: true,
  login: provider => ipcRenderer.invoke('aion:login', provider),
  chooseFolder: () => ipcRenderer.invoke('aion:choose-folder'),
  chooseVideo: () => ipcRenderer.invoke('aion:choose-video'),
  chooseOAuthClient: () => ipcRenderer.invoke('aion:choose-oauth-client'),
  openExternal: url => ipcRenderer.invoke('aion:open-external', String(url)),
  setDirty: dirty => ipcRenderer.send('aion:dirty', !!dirty),
});
