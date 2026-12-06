const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('aionDesktop', {
  isDesktop: true,
  login: provider => ipcRenderer.invoke('aion:login', provider),
  chooseFolder: title => ipcRenderer.invoke('aion:choose-folder', title === undefined ? undefined : String(title)),
  chooseFile: kind => ipcRenderer.invoke('aion:choose-file', String(kind)),
  chooseVideo: () => ipcRenderer.invoke('aion:choose-video'),
  chooseOAuthClient: () => ipcRenderer.invoke('aion:choose-oauth-client'),
  openExternal: url => ipcRenderer.invoke('aion:open-external', String(url)),
  setDirty: dirty => ipcRenderer.send('aion:dirty', !!dirty),
  notify: payload => ipcRenderer.invoke('aion:notify', payload),
});
