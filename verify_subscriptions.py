"""Explicit, small live checks; never runs at ordinary app startup."""
import concurrent.futures
import json
from pathlib import Path
from studio.ai import AIService
from studio.subscriptions import Subscriptions
from studio.planning import build_packet, parse_reply

root = Path(__file__).resolve().parent.parent
data = root / '.runtime/demo-data'
settings = json.loads((data / 'settings.json').read_text(encoding='utf-8')) if (data/'settings.json').exists() else {'provider':'codex'}
service = Subscriptions(data, AIService(settings, data/'ai'))
packet = build_packet('실제 게임 개발 녹화 30초를 편집하려고 합니다. 회피 10초, 배치 10초, 확인 10초 순서입니다. 제목과 편집 목표를 4줄 이내의 짧은 기획 초안으로 정리해 주세요.', '', [])

def check(provider):
    result = {'provider':provider, 'connection':service.check(provider)}
    print(json.dumps({'provider':provider,'connectionStatus':result['connection']['status']},ensure_ascii=False),flush=True)
    try:
        text, evidence = service.chat(provider, packet)
        parsed = parse_reply(text)
        result.update(ok=True,evidence=evidence,reply=parsed)
    except Exception as exc:
        result.update(ok=False,error=str(exc))
    (root/'reports'/f'2026-10-23-desktop-live-{provider}.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'provider':provider,'ok':result['ok'],'evidence':result.get('evidence'),'error':result.get('error')},ensure_ascii=False),flush=True)
    return result

if __name__ == '__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(check, ('codex','claude','gemini')))
    raise SystemExit(0 if all(r['ok'] for r in results) else 1)
