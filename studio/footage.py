"""What each cut shows in the final video: a Unity capture (automatic demo / camera cuts), the OBS recording
of the AI building the scene (dev cuts), or a video the creator picks (screen / manual cuts).

Files stay where they are and are only referenced; AI storyboard cuts never reach the final video.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .capture import submit_capture, wait_capture
from .store import Invalid, now

CAPTURE_SECONDS = 8
KINDS = {'demo': 'capture', 'camera': 'capture', 'dev': 'recording', 'screen': 'file', 'manual': 'file', 'concept': 'skip'}


def cut_plan(project):
    stored = ((project.get('footage') or {}).get('cuts')) or {}
    builds = ((project.get('production') or {}).get('scenes')) or {}
    plan = []
    for scene in project.get('scenes', []):
        for cut in scene.get('cuts') or []:
            kind = KINDS.get(cut.get('source'), 'skip')
            footage = stored.get(cut['id'])
            if not footage and kind == 'recording':
                path = ((builds.get(scene['id']) or {}).get('recording') or {}).get('path')
                if path and Path(path).is_file():
                    footage = {'source': 'recording', 'path': path}
            plan.append({'cutId': cut['id'], 'sceneId': scene['id'], 'source': cut.get('source'), 'kind': kind,
                         'content': cut.get('content', ''), 'footage': footage})
    return plan


@dataclass
class FootageTools:
    submit_capture: Callable = submit_capture
    wait: Callable = wait_capture


class FootageService:
    def __init__(self, studio, tools=None):
        self.studio = studio
        self.tools = tools or FootageTools()

    def plan(self, project_id):
        return {'cuts': cut_plan(self.studio.store.get(project_id))}

    def _put(self, project_id, cut_id, record):
        return self.studio.store.mutate(project_id, lambda p: p.setdefault('footage', {}).setdefault('cuts', {}).update({cut_id: record}))

    def capture(self, project_id, data):
        """Film every automatic-demo and camera cut that has no footage yet, with its scene's demo menu."""
        if self.studio.build._busy():
            raise Invalid('유니티가 다른 작업(제작·촬영) 중이에요. 끝난 뒤 다시 눌러 주세요.')
        game = self.studio.build._game()
        project = self.studio.store.get(project_id)
        scene_id = data.get('sceneId')
        todo = [c for c in cut_plan(project) if c['kind'] == 'capture' and not c['footage']
                and (not scene_id or c['sceneId'] == scene_id)]
        if not todo:
            raise Invalid('새로 찍을 자동 촬영 컷이 없어요.')
        builds = ((project.get('production') or {}).get('scenes')) or {}
        order = {c['id']: (si + 1, ci + 1) for si, s in enumerate(project['scenes']) for ci, c in enumerate(s.get('cuts') or [])}
        root = Path(self.studio.settings.get('mediaRoot') or self.studio.root / 'media')
        folder = root / 'Sources' / f'{datetime.now():%Y-%m-%d}-aion-{project_id[:8]}'

        def run(progress, cancel):
            folder.mkdir(parents=True, exist_ok=True)
            for i, cut in enumerate(todo):
                self.studio.check_cancel(cancel)
                scene_no, cut_no = order[cut['cutId']]
                progress(i / len(todo), f'장면 {scene_no} 컷 {cut_no} 촬영 중')
                output = folder / f'scene-{scene_no}-cut-{cut_no}-{datetime.now():%H%M%S}.mp4'
                # Other camera presets arrive with 11/5; every capture uses the game camera for now.
                request_id = self.tools.submit_capture(str(game), {
                    'scene': '', 'camera': 'game', 'seconds': CAPTURE_SECONDS, 'output': str(output),
                    'demoMenu': (builds.get(cut['sceneId']) or {}).get('demoMenu') or ''})
                result = self.tools.wait(str(game), request_id, timeout=180, cancel=cancel)
                if not result.get('ok'):
                    raise Invalid(f'장면 {scene_no} 컷 {cut_no} 촬영에 실패했어요: ' + (result.get('error') or ''))
                self._put(project_id, cut['cutId'], {'source': 'capture', 'path': result['output'],
                                                     'duration': (result.get('frames') or 0) / 60, 'demoRan': result.get('demoRan'), 'at': now()})
            return {'cuts': len(todo)}

        return self.studio.jobs.submit('footage-capture', run, project_id, 'game')

    def attach(self, project_id, data):
        """A video the creator recorded (screen or own demo) for one cut; used in place, never copied or changed."""
        cut = next((c for c in cut_plan(self.studio.store.get(project_id)) if c['cutId'] == data.get('cutId')), None)
        if not cut or cut['kind'] == 'skip':
            raise Invalid('영상을 붙일 수 없는 컷이에요.')
        raw = data.get('path') or ''
        # Never touch a network share: merely opening \\host\share makes Windows sign in to that host.
        if not isinstance(raw, str) or raw.startswith(('\\\\', '//')):
            raise Invalid('이 PC에 있는 영상 파일을 골라 주세요.')
        path = Path(raw)
        if not path.is_absolute() or not path.is_file():
            raise Invalid('영상 파일을 찾지 못했어요. 파일 위치를 다시 골라 주세요.')
        try:
            info = self.studio.media.probe(path)
        except Exception as exc:
            raise Invalid('영상 파일을 읽지 못했어요.') from exc
        if not info.get('width') or not info.get('duration'):
            raise Invalid('영상이 들어 있는 파일을 골라 주세요.')
        return self._put(project_id, cut['cutId'], {'source': 'file', 'path': str(path), 'duration': info['duration'], 'at': now()})
