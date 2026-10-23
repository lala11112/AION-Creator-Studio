"""Render the native QA project's selected Pretendard font from real source media."""
import hashlib
import json
from pathlib import Path
from studio.store import ProjectStore
from studio.media import MediaEngine
from studio.fonts import font_file

root=Path(__file__).resolve().parent.parent
report=json.loads((root/'reports/2026-10-23-desktop-native.json').read_text(encoding='utf-8'))
store=ProjectStore(Path(report['qa']))
project=store.get('df7b2895d5cb4ea091e8da21acfeb81a')
assert project['style']['fontFamily']=='Pretendard'
engine=MediaEngine()
output=engine.render(project,lambda aid:store.resolve_asset(project['id'],aid),store.project_dir(project['id'])/'desktop-font-output')
evidence={'ok':True,'projectFont':project['style']['fontFamily'],'fontSha256':hashlib.sha256(font_file('Pretendard').read_bytes()).hexdigest(),'output':output}
(root/'reports/2026-10-23-desktop-font-render.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'ok':True,'duration':output['duration'],'validation':output['validation']},ensure_ascii=False))
