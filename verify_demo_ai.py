"""Run one real document analysis and one real scene plan on the prepared demo."""
import json
from pathlib import Path
import time
from studio.server import Studio
from studio.store import atomic_json

root=Path(__file__).resolve().parent.parent
seed=json.loads((root/'reports'/'2026-10-23-demo-seed.json').read_text(encoding='utf-8'))
studio=Studio(Path(seed['dataDirectory']))
pid=seed['projectId']
records=[]

def wait(job):
    previous=''
    while True:
        current=studio.jobs.get(job['id'])
        text=current['status']+': '+current.get('message','')
        if text!=previous: print(text,flush=True);previous=text
        if current['status'] not in ('queued','running'):
            if current['status']!='succeeded': raise RuntimeError(current.get('error',current['status']))
            records.append({'id':current['id'],'kind':current['kind'],'status':current['status'],'result':current.get('result')})
            return current
        time.sleep(.5)

try:
    before=studio.store.get(pid)
    wait(studio.project_job(pid,'style-extract',{}))
    p=studio.store.get(pid)
    chosen=[{'id':c['id'],'rule':c['rule']} for c in p['brief']['candidates'] if c['evidence']=='document']
    if not chosen: raise RuntimeError('AI returned no grounded styles for the explicit demo guide')
    studio.approve_style(pid,{'documentId':p['brief']['id'],'selections':chosen})
    wait(studio.project_job(pid,'scene-plan',{'sceneId':p['scenes'][0]['id']}))
    final=studio.store.get(pid)
    assert before['brief']['text']==final['brief']['text']
    assert [s['script'] for s in before['scenes']]==[s['script'] for s in final['scenes']]
    atomic_json(root/'reports'/'2026-10-23-live-ai.json',{'actualProvider':'codex','projectId':pid,'jobs':records,'documentPreserved':True,'scriptsPreserved':True,'groundedRulesApplied':len(chosen)})
    print('Real AI analysis and scene planning verified; source text and scripts preserved.',flush=True)
finally:
    studio.jobs.shutdown()
