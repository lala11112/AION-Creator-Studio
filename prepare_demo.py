"""Create a separate demo from existing recorded footage; never starts recording."""
import hashlib
import json
from pathlib import Path
import subprocess

from studio.server import Studio
from studio.store import uid, atomic_json


def main():
    root = Path(__file__).resolve().parent.parent
    data = root / '.runtime' / 'demo-data'
    receipt = root / 'reports' / '2026-10-23-demo-seed.json'
    if receipt.exists():
        raise RuntimeError('Demo already exists; preserve it instead of reseeding.')
    source = Path(r'D:\HaijakMedia\Projects\HaijakSoulslikeHome\Sources\2026-09-19-feedback\2026-09-19 20-28-09.mp4')
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    studio = Studio(data)
    try:
        project = studio.store.create('하이작 개발 기록 · 30초 편집 데모', 'script')
        pid = project['id']
        asset, _ = studio.store.import_asset(pid, source, {'provenance':'Actual OBS recording of automatic Unity demonstrations, 2026-09-19; not human play input'})
        studio.asset_metadata(pid, asset)
        cuts = [(8.5,18.5,'회피와 반격','회피와 반격을 확인합니다.'),
                (101,111,'배치 살펴보기','기둥과 화로의 배치를 살펴봅니다.'),
                (241,251,'바뀐 배치 확인','바꾼 배치에서 다시 확인합니다.')]
        frames = data / 'demo-reference-frames'
        frames.mkdir(parents=True, exist_ok=False)
        scenes=[]
        for i,(start,end,title,caption) in enumerate(cuts,1):
            frame = frames / f'actual-recording-frame-{i}.png'
            subprocess.run([studio.media.ffmpeg,'-v','error','-n','-ss',str(start+2),'-i',str(source),'-frames:v','1','-vf','scale=960:-2',str(frame)],check=True)
            image,_ = studio.store.import_asset(pid, frame, {'generated':False,'sourceRecordingTime':start+2})
            scenes.append({'id':uid(),'title':title,'script':caption,'speaker':'설명 자막',
                'description':'실제 개발 녹화에서 확인하는 장면. 자동 시연 기록이며 사람의 직접 반응이 아닙니다.',
                'shotPrompt':'게임 개발 기록을 설명하는 콘티. 실제 기록의 동작과 공간을 설명하고 임의의 사건을 만들지 않습니다.',
                'status':'filmed','included':True,'duration':end-start,'videoIn':start,'videoOut':end,
                'videoAssetId':asset['id'],'voiceAssetId':None,'imageAssetId':image['id'],'storyboards':[],
                'captions':[{'id':uid(),'start':0,'end':end-start,'text':caption+'\n실제 개발 녹화 · 자동 시연'}]})
        def apply(p):
            p['scenes']=scenes
            p['style'].update(fontSize=48,stroke=3,originalVolume=1,bgmVolume=0,outputWidth=1920,outputHeight=1080)
            p['demoDisclosure']='실제 Unity 개발 화면 녹화의 자동 시연·배치 조작 구간. 설명 자막은 이번 데모용 초안입니다.'
        studio.store.mutate(pid,apply)
        document = ('# 하이작 자료 기반 데모 기획\n\n'
                    '## 보존된 스타일 문서에서 가져온 기준\n'
                    '자막으로 욕·반전·되받기를 먼저 알려주지 않는다.\n'
                    '설명용 측면·근접·위쪽 구도를 활용한다. 실제 플레이·조건 비교·승패는 기본 게임 카메라와 HUD를 유지한다.\n'
                    '사용자 원문·선택 녹음·확인된 피드백을 보존한다.\n\n'
                    '## 이번 데모의 표시 설정\n'
                    '자막은 흰색 #FFFFFF, 하단, 글자 크기 48, 외곽선 3으로 표시한다.\n\n'
                    '## 이번 영상의 내용\n'
                    '2026-09-19 실제 개발 녹화의 회피·배치·확인 구간을 10초씩 연결한다. 자동 시연 기록이다.\n'
                    '설명 자막은 이 시연을 위해 작성한 초안이며 기존 사용자 대사의 인용이 아니다.\n')
        studio.import_brief(pid, {'name':'하이작 자료 기반 데모 기획.md','text':document})
        assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
        atomic_json(receipt,{'projectId':pid,'dataDirectory':str(data),'source':str(source),
            'sourceSha256':source_hash,'sourcePreserved':True,'cuts':[{'start':a,'end':b,'title':c} for a,b,c,_ in cuts],
            'disclosure':'Actual screen recording of automatic Unity demonstrations; not human play input; demo captions are new drafts.'})
        print(json.dumps({'prepared':True,'projectId':pid,'duration':30,'sourcePreserved':True},ensure_ascii=False))
    finally:
        studio.jobs.shutdown()


if __name__ == '__main__': main()
