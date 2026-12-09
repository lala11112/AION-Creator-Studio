const { app, BrowserWindow, dialog, ipcMain, Menu, Notification, shell } = require('electron');
const { spawn } = require('node:child_process');
const { createNotifier } = require('./notify.cjs');
const { loginProgram } = require('./cli.cjs');
const { engineCommand, engineEnv, windowsReason, refusedMessage, keepTail, endedMessage } = require('./engine.cjs');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');

const argument = name => process.argv.find(v => v.startsWith(`--${name}=`))?.slice(name.length + 3);
const localConfig = path.join(__dirname, 'local-config.json');
let config = {};
try { config = fs.existsSync(localConfig) ? JSON.parse(fs.readFileSync(localConfig, 'utf8')) : {}; } catch { config = {}; }
// The build bakes in the build PC's project folder (desktop/package.cjs). On another PC or Windows user that folder
// does not exist, so the data goes to this user's own app-data folder instead of C:\Users\<build user>\...
const builtRoot = config.projectRoot && fs.existsSync(config.projectRoot) ? config.projectRoot : null;
const runtime = builtRoot ? path.join(builtRoot, '.runtime')
  : app.isPackaged ? path.join(app.getPath('appData'), 'AION Creator Studio') : path.resolve(__dirname, '../..', '.runtime');
const dataRoot = argument('data-dir') || path.join(runtime, builtRoot || !app.isPackaged ? 'demo-data' : 'data');
const profile = argument('profile-dir') || path.join(runtime, builtRoot || !app.isPackaged ? 'desktop-profile' : 'profile');
app.setPath('userData', profile);
app.setName('AION Creator Studio');
app.setAppUserModelId('kr.aion.creatorstudio');

// The last seven are the makers' own install pages (준비물 챙기기 › 직접 설치하기; studio/setup_tools.py SPEC `page`).
const EXTERNAL_HOSTS = new Set(['fal.ai', 'console.cloud.google.com', 'developers.google.com', 'studio.youtube.com', 'www.youtube.com',
  'code.claude.com', 'github.com', 'antigravity.google', 'www.gyan.dev', 'gitforwindows.org', 'docs.astral.sh', 'obsproject.com']);
// Files the screens may ask for: footage for a cut, a voice take for a line, a style guide for a series, a 3D model
// (or one of its animations) for a series' game.
const FILE_KINDS = {
  media: {title:'컷에 쓸 영상·사진 선택', filters:[{name:'영상·사진', extensions:['mp4','mov','mkv','webm','avi','m4v','png','jpg','jpeg','webp']}]},
  audio: {title:'대사 녹음 파일 선택', filters:[{name:'녹음', extensions:['wav','mp3','m4a','aac','flac','ogg','mp4','mov','webm']}]},
  document: {title:'채널 스타일 문서 선택', filters:[{name:'문서', extensions:['md','txt']}]},
  model: {title:'3D 모델 파일 선택', filters:[{name:'3D 모델', extensions:['glb','fbx']}]},
};
let window, backend, launch, closing = false, dirty = false;
const sessionPath = path.join(profile, `backend-${crypto.randomUUID()}.json`);
const ownerToken = crypto.randomBytes(32).toString('hex');
fs.mkdirSync(profile, { recursive: true });

function ownsSender(event) {
  return !!window && event.sender === window.webContents && event.senderFrame === window.webContents.mainFrame &&
    new URL(event.senderFrame.url).origin === new URL(launch.url).origin;
}

async function startBackend() {
  const { executable, args } = engineCommand(app.isPackaged, process.resourcesPath, __dirname);
  args.push('--no-browser', '--data-dir', dataRoot, '--session-file', sessionPath, '--owner-token',ownerToken,'--watch-stdin','--parent-pid',String(process.pid));
  try {
    backend = spawn(executable, args, { cwd: path.dirname(executable), env: engineEnv(), windowsHide:true,detached:true, stdio:['pipe','ignore','pipe'] });
  } catch (error) {
    throw Error(refusedMessage(error, executable, windowsReason(executable)));
  }
  // The engine's error output is read for as long as it runs (a pipe nobody reads would stop the engine) and only its
  // end is kept: when the engine ends before it is ready, those lines are the only word on why.
  let failed = false, refused = null, said = Buffer.alloc(0);
  backend.stderr.on('data', chunk => { said = keepTail(said, chunk); });
  backend.on('error', error => { failed = true; refused = error; });
  backend.on('exit', () => {
    failed = true;
    if (window && !closing) {
      dialog.showErrorBox('딸깍 PD 엔진 종료', '편집 엔진이 종료되었습니다. 저장된 프로젝트는 유지됩니다. 앱을 다시 실행해 주세요.');
      closing = true;
      app.quit();
    }
  });
  const deadline = Date.now() + 45000;
  while (Date.now() < deadline) {
    if (fs.existsSync(sessionPath)) {
      launch = JSON.parse(fs.readFileSync(sessionPath, 'utf8'));
      const url = new URL(launch.url);
      if (url.hostname !== '127.0.0.1' || url.protocol !== 'http:' || launch.ownerToken !== ownerToken)
        throw Error('잘못된 로컬 실행 정보입니다.');
      return;
    }
    if (failed) {
      if (refused) throw Error(refusedMessage(refused, executable));
      await new Promise(resolve => setTimeout(resolve, 300));   // its last lines may still be on their way
      throw Error(endedMessage(said));
    }
    await new Promise(resolve => setTimeout(resolve, 200));
  }
  throw Error('편집 엔진 시작 시간이 초과되었습니다.');
}

async function stopBackend() {
  if (!backend || backend.exitCode !== null) return;
  backend.stdin.end();
  try {
    const cookies = await window.webContents.session.cookies.get({url:new URL(launch.url).origin});
    await fetch(new URL('/api/shutdown', launch.url), {method:'POST', headers:{
      'Content-Type':'application/json', 'Origin':new URL(launch.url).origin,
      'Cookie':cookies.map(c => `${c.name}=${c.value}`).join('; ')}, body:'{}'});
  } catch { /* Fall through to bounded cleanup of this child only. */ }
  for (let i=0; i<60 && backend.exitCode === null; i++) await new Promise(r => setTimeout(r, 200));
  if (backend.exitCode === null) {
    await new Promise(resolve => {
      const killer = spawn('taskkill.exe', ['/PID',String(backend.pid),'/T','/F'], {windowsHide:true,stdio:'ignore'});
      killer.once('exit',resolve); killer.once('error',resolve);
    });
  }
  try { fs.unlinkSync(sessionPath); } catch { }
}

async function createWindow() {
  await startBackend();
  const origin = new URL(launch.url).origin;
  // The screens are a stage drawn at 1440 x 900 and scaled to the window: open at that size, and stop before the text gets too small.
  window = new BrowserWindow({width:1440,height:900,useContentSize:true,minWidth:1180,minHeight:760,
    title:'딸깍 PD',backgroundColor:'#10141b',show:false,
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),nodeIntegration:false,contextIsolation:true,sandbox:true,
      partition:'persist:aion',spellcheck:false}});
  Menu.setApplicationMenu(null);
  // Only the app's own page may use the microphone (line recording) and write to the clipboard (copying the shot
  // list); camera, screen, clipboard reading and everything else stay denied.
  const micOnly = (permission, details, requestingOrigin) => permission === 'media' && requestingOrigin === origin
    && (!details || !details.mediaTypes || details.mediaTypes.every(type => type === 'audio'));
  const allowed = (permission, details, requestingOrigin) => micOnly(permission, details, requestingOrigin)
    || (permission === 'clipboard-sanitized-write' && requestingOrigin === origin);
  window.webContents.session.setPermissionRequestHandler((contents, permission, callback, details) =>
    callback(allowed(permission, details, new URL(details.requestingUrl || contents.getURL()).origin)));
  window.webContents.session.setPermissionCheckHandler((_, permission, requestingOrigin, details) =>
    requestingOrigin === origin && ((permission === 'media' && (!details || details.mediaType !== 'video'))
      || permission === 'clipboard-sanitized-write'));
  window.webContents.setWindowOpenHandler(() => ({action:'deny'}));
  window.webContents.on('will-navigate', (event, url) => {if (new URL(url).origin !== origin) event.preventDefault();});
  window.webContents.on('will-attach-webview', event => event.preventDefault());
  window.webContents.on('page-title-updated', event => event.preventDefault());
  window.webContents.session.on('will-download', async (event, item) => {
    if (new URL(item.getURL()).origin !== origin) {event.preventDefault(); return;}
    item.setSaveDialogOptions({title:'영상 저장',defaultPath:path.join(app.getPath('videos'),item.getFilename())});
  });
  ipcMain.on('aion:dirty', (event,value) => {if (ownsSender(event)) dirty = !!value;});
  // Two short lines of text only; it flashes the taskbar and shows a toast while the window is in the back.
  const notify = createNotifier({ Notification, getWindow: () => window });
  ipcMain.handle('aion:notify', (event, payload) => (ownsSender(event) ? notify(payload) : false));
  ipcMain.handle('aion:choose-folder', async (event, title) => {
    // Read-only selection: the app scans the chosen folder and never writes into it.
    if (!ownsSender(event)) throw Error('허용되지 않은 폴더 선택 요청입니다.');
    const caption = typeof title === 'string' && title.length <= 40 ? title : '기획 폴더 선택';
    const result = await dialog.showOpenDialog(window, {title:caption, properties:['openDirectory']});
    return result.canceled || !result.filePaths.length ? null : result.filePaths[0];
  });
  ipcMain.handle('aion:choose-file', async (event, kind) => {
    // Read-only selection of one file of a fixed kind; the backend checks it again before using it.
    if (!ownsSender(event) || !Object.hasOwn(FILE_KINDS, kind)) throw Error('허용되지 않은 파일 선택 요청입니다.');
    const {title, filters} = FILE_KINDS[kind];
    const result = await dialog.showOpenDialog(window, {title, properties:['openFile'], filters});
    return result.canceled || !result.filePaths.length ? null : result.filePaths[0];
  });
  ipcMain.handle('aion:choose-video', async (event) => {
    // Read-only selection for a cut's footage: the backend uses the file in place and never changes it.
    if (!ownsSender(event)) throw Error('허용되지 않은 파일 선택 요청입니다.');
    const result = await dialog.showOpenDialog(window, {title:'컷에 쓸 영상 선택', properties:['openFile'],
      filters:[{name:'영상', extensions:['mp4','mov','mkv','webm','avi','m4v']}]});
    return result.canceled || !result.filePaths.length ? null : result.filePaths[0];
  });
  ipcMain.handle('aion:choose-oauth-client', async (event) => {
    // Only the Google desktop OAuth client JSON; the backend validates the file again.
    if (!ownsSender(event)) throw Error('허용되지 않은 파일 선택 요청입니다.');
    const result = await dialog.showOpenDialog(window, {title:'Google OAuth 클라이언트 JSON 선택', properties:['openFile'], filters:[{name:'JSON', extensions:['json']}]});
    return result.canceled || !result.filePaths.length ? null : result.filePaths[0];
  });
  ipcMain.handle('aion:open-external', async (event, value) => {
    // Links open only in the system browser, only over https, and only on the fixed host list.
    if (!ownsSender(event)) throw Error('허용되지 않은 링크 요청입니다.');
    let url;
    try { url = new URL(String(value)); } catch { throw Error('이 링크는 앱에서 열 수 없어요.'); }
    if (url.protocol !== 'https:' || url.username || url.password || !EXTERNAL_HOSTS.has(url.hostname))
      throw Error('이 링크는 앱에서 열 수 없어요.');
    await shell.openExternal(url.href);
    return true;
  });
  ipcMain.handle('aion:login', async (event, provider) => {
    if (!ownsSender(event) || !['codex','claude','gemini'].includes(provider)) throw Error('허용되지 않은 로그인 요청입니다.');
    const home = os.homedir();
    if (provider === 'gemini') {
      // This CLI has no auth subcommand; use the installed official app for login.
      const candidates = [path.join(home,'AppData','Local','Programs','Antigravity','Antigravity.exe'), path.join(home,'AppData','Local','Antigravity','Antigravity.exe')];
      const executable = candidates.find(p => fs.existsSync(p));
      if (executable) {spawn(executable, [], {detached:true,stdio:'ignore'}).unref(); return 'Antigravity 앱에서 계정 로그인을 확인한 뒤 연결 확인을 눌러 주세요.';}
      return 'Antigravity 앱의 계정 메뉴에서 로그인한 뒤 연결 확인을 눌러 주세요.';
    }
    const executable = loginProgram(provider, home);
    if (!executable) return '공식 CLI를 찾지 못했습니다. 기존 앱에서 로그인한 뒤 연결 확인을 눌러 주세요.';
    const command = `& '${executable.replaceAll("'", "''")}' ${provider === 'claude' ? 'auth login' : 'login'}; Read-Host 'Enter to close'`;
    spawn('powershell.exe', ['-NoProfile','-NoExit','-Command',command], {detached:true,windowsHide:false,stdio:'ignore'}).unref();
    return '공식 로그인 창을 열었습니다. 완료한 뒤 연결 확인을 눌러 주세요.';
  });
  window.on('close', event => {
    if (closing) return;
    event.preventDefault();
    // Closing never cancels a fal.ai generation: it stays on fal and can be collected with 결과 가져오기 in the next run (C-01).
    const message = dirty ? '저장하지 않은 변경이 있습니다. 종료하면 이 변경을 잃을 수 있습니다.' : '진행 중인 AI 영상은 취소되지 않아요. 다음 실행 때 결과 가져오기로 받을 수 있어요. 다른 진행 중 작업은 종료와 함께 중단됩니다.';
    const selected = dialog.showMessageBoxSync(window,{type:'question',buttons:['계속 작업','앱 종료'],defaultId:0,cancelId:0,title:'딸깍 PD 종료',message});
    if (selected !== 1) return;
    closing = true;
    stopBackend().finally(() => {window.destroy(); app.quit();});
  });
  await window.loadURL(launch.url);
  window.show();
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => {if(window){if(window.isMinimized())window.restore();window.focus();}});
  app.whenReady().then(createWindow).catch(async error => {
    closing = true;
    dialog.showErrorBox('딸깍 PD 실행', error.message);
    await stopBackend(); app.quit();
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', event => {
    if (backend && backend.exitCode === null && !closing) {
      event.preventDefault();
      if (window) window.close();
      else {closing=true;stopBackend().finally(()=>app.quit());}
    }
  });
}
