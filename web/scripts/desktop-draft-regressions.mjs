import {_electron as electron,expect} from '@playwright/test';
import fs from 'node:fs';import path from 'node:path';import {createRequire} from 'node:module';import {fileURLToPath} from 'node:url';
const require=createRequire(import.meta.url),appRoot=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..'),root=path.dirname(appRoot);
const evidence=JSON.parse(fs.readFileSync(path.join(root,'reports/2026-10-23-desktop-native.json'),'utf8'));
const qa=path.join(root,'.runtime','desktop-draft-regression-'+Date.now()),pid='df7b2895d5cb4ea091e8da21acfeb81a';
fs.mkdirSync(path.join(qa,'projects'),{recursive:true});fs.cpSync(path.join(evidence.qa,'projects',pid),path.join(qa,'projects',pid),{recursive:true});
fs.writeFileSync(path.join(qa,'settings.json'),JSON.stringify({provider:'codex'}));
const report={cases:[]};let instance;
try{
 instance=await electron.launch({executablePath:process.env.AION_PACKAGED_EXE||require('../../desktop/node_modules/electron'),args:[...(process.env.AION_PACKAGED_EXE?[]:[path.join(appRoot,'desktop')]),`--data-dir=${qa}`,`--profile-dir=${path.join(qa,'profile')}`],env:{...process.env,ELECTRON_RUN_AS_NODE:undefined},timeout:60000});
 const page=await instance.firstWindow();await expect(page.getByRole('heading',{name:'대화로 시작하는 기획'})).toBeVisible({timeout:60000});
 await page.getByRole('button',{name:'기획 초안 검토 →'}).last().click();
 let release;const hold=new Promise(resolve=>release=resolve);
 await page.route('**/planning-scratch',async route=>{await hold;await route.continue();});
 await page.getByLabel('AI 기획 초안').fill('수정 중인 내 기획을 보존해 주세요.');
 try{await expect(page.getByRole('button',{name:'＋ 새 영상',exact:true})).toBeDisabled({timeout:1200});report.cases.push({name:'project creation waits for scratch save',ok:true});}catch{report.cases.push({name:'project creation waits for scratch save',ok:false});}
 release();
 await expect.poll(async()=>{const d=await page.evaluate(async pid=>(await fetch(`/api/projects/${pid}/planning`)).json(),pid);return d.scratch?.draft;}).toBe('수정 중인 내 기획을 보존해 주세요.');
 await page.getByRole('button',{name:'기획 초안 검토 →'}).last().click();
 try{await expect(page.getByLabel('AI 기획 초안')).toHaveValue('수정 중인 내 기획을 보존해 주세요.',{timeout:1000});report.cases.push({name:'reselect proposal preserves manual edits',ok:true});}catch{report.cases.push({name:'reselect proposal preserves manual edits',ok:false});}
 await page.getByLabel('AI 기획 초안').fill('보관되어야 하는 최종 수정 초안');
 await expect.poll(async()=>{const d=await page.evaluate(async pid=>(await fetch(`/api/projects/${pid}/planning`)).json(),pid);return d.scratch?.draft;}).toBe('보관되어야 하는 최종 수정 초안');
 await page.getByRole('button',{name:'새 대화',exact:true}).click();
 const archive=await page.evaluate(async pid=>(await fetch(`/api/projects/${pid}/planning`)).json(),pid);
 report.cases.push({name:'archived conversation preserves edited proposal',ok:archive.archives.at(-1).messages.some(m=>m.editedDraft==='보관되어야 하는 최종 수정 초안')});
}catch(e){report.error=e.message;}finally{if(instance){await instance.evaluate(({dialog})=>{dialog.showMessageBoxSync=()=>1;}).catch(()=>{});await instance.close().catch(()=>{});}}
report.ok=!report.error&&report.cases.length===3&&report.cases.every(x=>x.ok);
fs.writeFileSync(path.join(root,'reports',`2026-10-23-desktop-draft-${process.env.AION_PACKAGED_EXE?'packaged-':''}${report.ok?'green':'red'}.json`),JSON.stringify(report,null,2));
console.log(JSON.stringify(report));process.exitCode=report.ok?0:1;
