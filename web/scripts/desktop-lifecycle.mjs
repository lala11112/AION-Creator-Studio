import {_electron as electron,expect} from '@playwright/test';
import fs from 'node:fs';import path from 'node:path';import {spawnSync} from 'node:child_process';import {fileURLToPath} from 'node:url';import {createRequire} from 'node:module';
const appRoot=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');const root=path.dirname(appRoot);
const qa=path.join(root,'.runtime','desktop-lifecycle-'+Date.now());fs.mkdirSync(qa,{recursive:true});
const dev=process.env.AION_TEST_DEV==='1';
const executable=dev?createRequire(import.meta.url)('../../desktop/node_modules/electron'):path.join(appRoot,'desktop/dist/AION Creator Studio-win32-x64/AION Creator Studio.exe');
let instance;const report={checks:[]};
try{
  instance=await electron.launch({executablePath:executable,args:[...(dev?[path.join(appRoot,'desktop')]:[]),`--data-dir=${qa}`,`--profile-dir=${path.join(qa,'profile')}`],env:{...process.env,ELECTRON_RUN_AS_NODE:undefined},timeout:60000});
  const page=await instance.firstWindow();await expect(page.getByRole('button',{name:'첫 영상 만들기 →'})).toBeVisible({timeout:60000});
  const mainPid=await instance.evaluate(()=>process.pid);
  const records=fs.readdirSync(path.join(qa,'profile')).filter(f=>/^backend-.*\.json$/.test(f));
  const ready=JSON.parse(fs.readFileSync(path.join(qa,'profile',records[0]),'utf8'));
  // Forced crash of exactly the Electron main started by this test, without /T.
  console.log('Crash test main PID',mainPid,'backend PID',ready.pid);
  const killed=spawnSync('taskkill.exe',['/PID',String(mainPid),'/F'],{windowsHide:true,encoding:'utf8'});
  if(killed.status!==0)throw Error('Test could not terminate its own Electron main.');
  const stopped=()=>{try{process.kill(ready.pid,0);return false;}catch{return true;}};
  await expect.poll(stopped,{timeout:20000}).toBeTruthy();
  report.checks.push('forced Electron main crash terminates its owned backend');
  const jobs=fs.existsSync(path.join(qa,'jobs'))?fs.readdirSync(path.join(qa,'jobs')):[];
  expect(jobs).toHaveLength(0);report.ok=true;
}catch(e){report.ok=false;report.error=e.message;}
finally{if(instance){await instance.evaluate(({dialog})=>{dialog.showMessageBoxSync=()=>1;}).catch(()=>{});await instance.close().catch(()=>{});}}
fs.writeFileSync(path.join(root,'reports',dev?'2026-10-23-desktop-lifecycle-dev.json':'2026-10-23-desktop-lifecycle.json'),JSON.stringify(report,null,2));
console.log(JSON.stringify(report));process.exitCode=report.ok?0:1;
