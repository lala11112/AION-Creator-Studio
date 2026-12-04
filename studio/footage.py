"""What each cut shows in the final video: a Unity capture (automatic demo / camera cuts), the OBS recording
of the AI building the scene (dev cuts), or a file the creator recorded anywhere (screen recording, camera or
phone footage, photo or screenshot) and picked, often from the series' materials folder.

Files stay where they are and are only referenced; AI storyboard cuts never reach the final video.
"""
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .capture import SCENE_CLIP_SECONDS, submit_capture, wait_capture
from .materials import cut_code
from .store import EXTENSIONS, Invalid, now

KINDS = {'demo': 'capture', 'camera': 'capture', 'dev': 'recording', 'screen': 'file', 'manual': 'file', 'image': 'file',
         'concept': 'skip'}
VIA = ('pick', 'ai', 'code')


def media_kind(path):
    suffix = Path(path).suffix.lower()
    return 'image' if suffix in EXTENSIONS['image'] else 'video' if suffix in EXTENSIONS['video'] else None


def cut_plan(project):
    stored = ((project.get('footage') or {}).get('cuts')) or {}
    builds = ((project.get('production') or {}).get('scenes')) or {}
    plan = []
    for scene_no, scene in enumerate(project.get('scenes', []), 1):
        for cut_no, cut in enumerate(scene.get('cuts') or [], 1):
            kind = KINDS.get(cut.get('source'), 'skip')
            footage = stored.get(cut['id'])
            if not footage and kind == 'recording':
                path = ((builds.get(scene['id']) or {}).get('recording') or {}).get('path')
                if path and Path(path).is_file():
                    footage = {'source': 'recording', 'path': path}
            if footage and not footage.get('media'):
                footage = {**footage, 'media': media_kind(footage['path']) or 'video'}
            plan.append({'cutId': cut['id'], 'sceneId': scene['id'], 'source': cut.get('source'), 'kind': kind,
                         'sceneNo': scene_no, 'cutNo': cut_no, 'code': cut_code(scene_no, cut_no),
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
        project = self.studio.store.get(project_id)
        game = self.studio.build._game(project)
        scene_id = data.get('sceneId')
        todo = [c for c in cut_plan(project) if c['kind'] == 'capture' and not c['footage']
                and (not scene_id or c['sceneId'] == scene_id)]
        if not todo:
            raise Invalid('새로 찍을 자동 촬영 컷이 없어요.')
        builds = ((project.get('production') or {}).get('scenes')) or {}
        folder = self.studio.build._media_root(project) / 'Sources' / f'{datetime.now():%Y-%m-%d}-aion-{project_id[:8]}'

        def run(progress, cancel):
            folder.mkdir(parents=True, exist_ok=True)
            for i, cut in enumerate(todo):
                self.studio.check_cancel(cancel)
                scene_no, cut_no = cut['sceneNo'], cut['cutNo']
                progress(i / len(todo), f'장면 {scene_no} 컷 {cut_no} 촬영 중')
                output = folder / f'scene-{scene_no}-cut-{cut_no}-{datetime.now():%H%M%S}.mp4'
                # Other camera presets arrive with 11/5; every capture uses the game camera for now.
                # Without the game's own text, unless the creator chose the text for this scene's clip.
                # For as long as the scene's demo was made to move (build.py): 8 s for a scene from before that.
                build = builds.get(cut['sceneId']) or {}
                request_id = self.tools.submit_capture(str(game), {
                    'scene': '', 'camera': 'game', 'output': str(output),
                    'seconds': build.get('demoSeconds') or SCENE_CLIP_SECONDS,
                    'demoMenu': build.get('demoMenu') or '', **({} if build.get('showUi') else {'hideUi': True})})
                result = self.tools.wait(str(game), request_id, timeout=180, cancel=cancel)
                if not result.get('ok'):
                    raise Invalid(f'장면 {scene_no} 컷 {cut_no} 촬영에 실패했어요: ' + (result.get('error') or ''))
                self._put(project_id, cut['cutId'], {'source': 'capture', 'path': result['output'], 'media': 'video',
                                                     'duration': (result.get('frames') or 0) / 60, 'demoRan': result.get('demoRan'), 'at': now()})
            self.studio.home.after_footage(project, progress, cancel)
            return {'cuts': len(todo)}

        return self.studio.jobs.submit('footage-capture', run, project_id, 'game')

    def attach(self, project_id, data):
        """A video or photo the creator recorded anywhere for one cut; used in place, never copied or changed."""
        cut = next((c for c in cut_plan(self.studio.store.get(project_id)) if c['cutId'] == data.get('cutId')), None)
        if not cut or cut['kind'] == 'skip':
            raise Invalid('영상을 붙일 수 없는 컷이에요.')
        raw = data.get('path') or ''
        # Never touch a network share: merely opening \\host\share makes Windows sign in to that host.
        if not isinstance(raw, str) or raw.startswith(('\\\\', '//')):
            raise Invalid('이 PC에 있는 파일을 골라 주세요. 다른 PC의 파일은 자료 폴더(동기화 폴더·USB)로 가져와요.')
        path = Path(raw)
        if not path.is_absolute() or not path.is_file():
            raise Invalid('파일을 찾지 못했어요. 파일 위치를 다시 골라 주세요.')
        media = media_kind(path)
        if not media:
            raise Invalid('영상(mp4·mov·mkv·webm·avi·m4v)이나 사진(png·jpg·webp) 파일을 골라 주세요.')
        try:
            info = self.studio.media.probe(path)
        except Exception as exc:
            raise Invalid('파일을 읽지 못했어요. 아직 동기화 중이면 끝난 뒤에 다시 골라 주세요.') from exc
        if not info.get('width') or (media == 'video' and not info.get('duration')):
            raise Invalid('화면이 들어 있는 영상이나 사진을 골라 주세요.')
        via = data.get('via') if data.get('via') in VIA else 'pick'
        return self._put(project_id, cut['cutId'], {'source': 'file', 'path': str(path), 'media': media,
                                                     'duration': info['duration'] if media == 'video' else None,
                                                     'via': via, 'at': now()})

    def clear(self, project_id, data):
        """Take a file off a cut (the file itself is untouched); the cut shows its "준비 중" card again."""
        cut_id = data.get('cutId')

        def apply(project):
            cuts = ((project.get('footage') or {}).get('cuts')) or {}
            if cut_id not in cuts:
                raise Invalid('이 컷에는 뺄 소재가 없어요.')
            del cuts[cut_id]
        return self.studio.store.mutate(project_id, apply)
