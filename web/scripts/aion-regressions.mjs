import {chromium,expect} from '@playwright/test';
import {spawn} from 'node:child_process';
import {mkdirSync,readFileSync,writeFileSync,existsSync,openSync,cpSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {resolve} from 'node:path';
const app=resolve(fileURLToPath(new URL('../..',import.meta.url))),root=resolve(app,'..');
const run=resolve(app,'.runtime',`regression-${Date.now()}`),data=resolve(run,'data');
mkdirSync(data,{recursive:true});
cpSync(resolve(root,'.runtime/demo-data/projects'),resolve(data,'projects'),{recursive:true});
writeFileSync(resolve(data,'settings.json'),JSON.stringify({provider:'api'}));
const file=resolve(run,'session.json'),log=openSync(resolve(run,'server.log'),'w');
const child=spawn(resolve(app,'.venv/Scripts/python.exe'),[resolve(app,'launch.py'),'--no-browser','--data-dir',data,'--session-file',file],{cwd:app,windowsHide:true,stdio:['ignore',log,log]});
let browser,token='';const results=[];
try{
 const deadline=Date.now()+20000;while(!existsSync(file)){if(Date.now()>deadline)throw Error('Test server not ready');await new Promise(r=>setTimeout(r,100));}
 const s=JSON.parse(readFileSync(file,'utf8'));token=new URL(s.url).searchParams.get('token')||'';
 browser=await chromium.launch({headless:true});
 const ctx=await browser.newContext({baseURL:new URL(s.url).origin,viewport:{width:1440,height:1050}});
 const runCase=async(name,fn)=>{const p=await ctx.newPage();try{await p.goto(s.url);await expect(p.getByRole('heading',{name:'내 기획을, 내 스타일로'})).toBeVisible();await fn(p);results.push({name,passed:true});console.log('PASS '+name);}catch(e){results.push({name,passed:false,error:String(e.message).replaceAll(token,'[redacted]')});console.log('FAIL '+name);}finally{await p.close();}};
 for(const [name,label,value] of [['negative trim','시작 시간','-1'],['reversed trim','끝 시간','1'],['beyond source trim','끝 시간','999999']]){
  await runCase(name,async p=>{
   await p.getByRole('button',{name:/02.*장면 콘티/}).click();
   await p.getByLabel('장면 대본',{exact:true}).fill('아직 저장하지 않은 대본');
   const field=p.getByLabel(label,{exact:true});await field.fill(value);await field.blur();
   await expect(p.getByRole('alert')).toContainText('원본 영상 범위',{timeout:5000});
   await expect(p.getByLabel('장면 대본',{exact:true})).toHaveValue('아직 저장하지 않은 대본');
   await expect(p.getByLabel(label,{exact:true})).toHaveValue(label==='시작 시간'?'8.5':'18.5');
   await expect(p.getByRole('heading',{name:'장면을 고르고, 내 말로 다듬기'})).toBeVisible();
  });
 }
 await runCase('excluded style remains excluded after reload',async p=>{
  const rows=p.getByRole('checkbox');const n=await rows.count();if(!n)throw Error('Fixture has no candidates');
  for(let i=0;i<n;i++)await rows.nth(i).uncheck();
  await p.getByRole('button',{name:'확인한 스타일 적용',exact:true}).click();
  await expect(p.getByText('확인한 스타일을 이 영상에 적용했어요.',{exact:true})).toBeVisible();
  await p.reload();await expect(p.getByRole('checkbox')).toHaveCount(n);
  for(let i=0;i<n;i++)await expect(p.getByRole('checkbox').nth(i)).not.toBeChecked();
 });
 await runCase('document save does not require AI and survives reload',async p=>{
  await p.getByLabel('기획 문서 내용').fill('수정한 문서 원문. 자막은 간단하게.');
  await p.getByLabel('문서 이름').fill('수정한 문서.md');
  await p.getByRole('button',{name:'저장',exact:true}).click();
  await expect(p.getByText('저장했어요.',{exact:true})).toBeVisible();await p.reload();
  await expect(p.getByLabel('기획 문서 내용')).toHaveValue('수정한 문서 원문. 자막은 간단하게.');
  await expect(p.getByLabel('문서 이름')).toHaveValue('수정한 문서.md');
  await expect(p.getByRole('checkbox')).toHaveCount(0);
 });
 writeFileSync(resolve(root,'reports',`2026-10-23-regressions-${results.every(r=>r.passed)?'green':'red'}.json`),JSON.stringify(results,null,2));
 if(results.some(r=>!r.passed))process.exitCode=1;
}catch(e){console.error(String(e.message).replaceAll(token||'__NO_TOKEN__','[redacted]'));process.exitCode=1;}finally{if(browser)await browser.close();child.kill();}
