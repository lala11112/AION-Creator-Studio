"""The home screen's own engine side: a light state reply, connecting a game, and the clip the home TV plays."""
import json
import os
import re
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .capture import DEMO_MENU_PREFIX, submit_capture, unity_project_open, unity_root, wait_capture
from .pygame_game import GAME_FILE, film_game, game_folder, play_game
from .pygame_prompts import scene_payload
from .series_store import LIMITS, clean_series, game_kind
from .store import Invalid, atomic_json, identifier, now

PACKAGE_JSON = Path('Packages') / 'com.haijak.aion-capture' / 'package.json'
CLIP_SECONDS = 8
CLIP_NAME = re.compile(r'clip-(\d{8}-\d{6}(?:-\d+)?)\.mp4')
DESCRIPTION = '게임을 만드는 과정을 한 편씩 영상으로 남겨요.'
NOT_UNITY = '유니티 게임 폴더가 아니에요. Assets 폴더가 있는 곳을 골라 주세요.'
NETWORK = ('\\\\', '//')
NO_GAME = '아직 만든 게임이 없어요'


@dataclass
class HomeTools:
    """The outside calls, replaceable in tests."""
    submit_capture: Callable = submit_capture
    wait: Callable = wait_capture
    editor_open: Callable = field(default=lambda game: unity_project_open(unity_root(game)))
    film: Callable = film_game
    play: Callable = play_game


def local_dir(path):
    r"""True when path is a folder on this PC. A network path is refused by its spelling alone: merely opening
    \\host\share makes Windows sign in to that host."""
    if not isinstance(path, str) or not path or path.startswith(NETWORK):
        return False
    try:
        return Path(path).is_dir()
    except (OSError, ValueError):
        return False


def is_unity_project(path):
    """A Unity project folder, or a folder holding one in Game/ (the same rule as capture.unity_root)."""
    return local_dir(path) and (unity_root(path) / 'Assets').is_dir()


def _product_name(path):
    """productName from the Unity project settings; '' when it cannot be read."""
    try:
        text = (unity_root(path) / 'ProjectSettings' / 'ProjectSettings.asset').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    found = re.search(r'^[ \t]*productName:[ \t]*(.*)$', text, re.MULTILINE)
    value = found.group(1).strip() if found else ''
    if len(value) >= 2 and value[0] == value[-1] == '"':
        # Unity writes names outside ASCII as a double-quoted YAML string with \uXXXX escapes, which JSON reads too.
        try:
            value = json.loads(value)
        except ValueError:
            value = value[1:-1]
    elif len(value) >= 2 and value[0] == value[-1] == "'":
        value = value[1:-1].replace("''", "'")
    # A lone surrogate from a broken escape cannot be saved as UTF-8.
    return ' '.join(str(value).encode('utf-8', 'ignore').decode('utf-8').split())


def series_name(path, taken):
    """The series name for a game: its Unity product name, else the folder's name; unique among taken, within the limit."""
    limit = LIMITS['name']
    name = (_product_name(path) or Path(path).name or '내 게임')[:limit].strip()
    if name not in taken:
        return name
    number = 2
    while True:
        suffix = f' {number}'
        candidate = name[:limit - len(suffix)].rstrip() + suffix
        if candidate not in taken:
            return candidate
        number += 1


def _same_game(a, b):
    key = lambda path: os.path.normcase(os.path.normpath(str(unity_root(path))))
    return key(a) == key(b)


def recorded_demo_menus(projects):
    """The demo menus these episodes' scene builds left, newest first, each once. Only menus a capture request
    takes (the rule of capture.submit_capture): one it refuses would leave the home TV empty for good."""
    records = [r for p in projects for r in ((p.get('production') or {}).get('scenes') or {}).values()]
    records.sort(key=lambda r: str(r.get('finishedAt') or ''), reverse=True)
    menus = []
    for record in records:
        menu = record.get('demoMenu')
        if (isinstance(menu, str) and menu.startswith(DEMO_MENU_PREFIX) and len(menu) <= 120 and '\n' not in menu
                and menu not in menus):
            menus.append(menu)
    return menus


def existing_demo_menus(game_path, menus):
    """Those of menus the game still has, in the same order: some .cs under the Unity project's Assets holds
    MenuItem("<menu>" word for word. Unity records a menu that is gone without its demo and reports no error."""
    wanted = {menu: f'MenuItem("{menu}"' for menu in menus}
    found = set()
    if wanted:
        for path in (unity_root(game_path) / 'Assets').rglob('*.cs'):
            try:
                text = path.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            found.update(menu for menu, needle in wanted.items() if needle in text)
            if len(found) == len(wanted):
                break
    return [menu for menu in menus if menu in found]


def pick_demo(menus, previous, advance):
    """The demo to record: the newest one, or with advance the one after the previous clip's (round to the first)."""
    if not menus:
        return ''
    if advance and previous in menus:
        return menus[(menus.index(previous) + 1) % len(menus)]
    return menus[0]


class HomeService:
    def __init__(self, studio, tools=None):
        self.studio = studio
        self.tools = tools or HomeTools()
        self.clip_jobs = {}  # series id -> the id of its latest home clip job
        self.window = None  # the play window last opened (a Python game), so a second press does not open another
        self.play_lock = threading.Lock()

    def _folder(self, series_id):
        return self.studio.root / 'home' / identifier(series_id)

    def _record(self, series_id):
        """What clip.json says about a series' clip, once the file it names is really there; None otherwise."""
        try:
            folder = self._folder(series_id)
            record = json.loads((folder / 'clip.json').read_text(encoding='utf-8'))
            if CLIP_NAME.fullmatch(record['file']) and (folder / record['file']).is_file():
                return record
        except (Invalid, OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def _clip(self, series_id):
        record = self._record(series_id)
        if not record:
            return None
        # The address changes with every new clip, so the screen never keeps playing the one before.
        return {'url': f'/api/series/{series_id}/home-clip?v={CLIP_NAME.fullmatch(record["file"])[1]}',
                'capturedAt': record.get('capturedAt'), 'uiHidden': bool(record.get('uiHidden')),
                'demoMenu': record.get('demoMenu') or ''}

    def _job(self, series_id):
        """This series' home clip job while it is queued or running, so a screen that comes back follows it again."""
        job_id = self.clip_jobs.get(series_id)
        job = self.studio.jobs.get(job_id) if job_id else None
        return job if job and job['status'] in ('queued', 'running') else None

    def clip_path(self, series_id):
        record = self._record(series_id)
        if not record:
            raise Invalid('아직 찍어 둔 내 게임 영상이 없어요.')
        return self._folder(series_id) / record['file']

    def start_clip(self, data):
        """Start filming a series' home clip. What would only fail minutes later is refused here, before anything runs."""
        data = data if isinstance(data, dict) else {}
        series = self.studio.series.get(data.get('seriesId'))
        if game_kind(series) == 'python':
            return self._start_python_clip(series)
        game = series.get('gameProjectPath')
        if not local_dir(game):
            raise Invalid('게임 폴더를 찾지 못했어요')
        if not (unity_root(game) / PACKAGE_JSON).is_file():
            raise Invalid('이 게임에는 아직 촬영 도구가 없어요')
        if not self.tools.editor_open(game):
            raise Invalid('유니티에서 게임을 열어 주세요')
        if self.studio.build._busy():
            raise Invalid('지금은 다른 촬영 중이에요')
        advance = data.get('next') is True
        job = self.studio.jobs.submit('home-clip', lambda progress, cancel: self._shoot(series, advance, cancel), None, 'game')
        self.clip_jobs[series['id']] = job['id']
        return {'job': job}

    def _shoot(self, series, advance, cancel):
        """Record the series' home clip and put it in place of the one before. The earlier clip stays until the new
        file is complete; an attempt that fails removes only its own half-written file."""
        game = series['gameProjectPath']
        store = self.studio.store
        episodes = [store.get(p['id']) for p in store.list() if (self.studio.series.of_project(p) or {}).get('id') == series['id']]
        menu = pick_demo(existing_demo_menus(game, recorded_demo_menus(episodes)),
                         (self._record(series['id']) or {}).get('demoMenu') or '', advance)
        output = self._new_file(series['id'])
        try:
            request_id = self.tools.submit_capture(game, {'scene': '', 'camera': 'game', 'seconds': CLIP_SECONDS,
                                                          'output': str(output), 'demoMenu': menu, 'hideUi': True})
            result = self.tools.wait(game, request_id, timeout=180, cancel=cancel)
            if not result.get('ok') or not output.is_file():
                # Unity's reason goes first: the home TV shows an error's first sentence only.
                raise Invalid(result.get('error') or '내 게임을 찍지 못했어요.')
        except Exception:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return self._hang(output, bool(result.get('uiHidden')), menu)

    def _python_game(self, series):
        """A Python series' game folder, once the AI has written its game file."""
        folder = game_folder(self.studio.root, series['id'])
        if not (folder / GAME_FILE).is_file():
            raise Invalid(NO_GAME)
        return folder

    def _start_python_clip(self, series):
        """A Python series' home clip: the runner films the game's own demo, with no window, Unity or OBS."""
        folder = self._python_game(series)
        if self.studio.build._busy():
            raise Invalid('지금은 다른 촬영 중이에요')
        job = self.studio.jobs.submit('home-clip', lambda progress, cancel: self._shoot_python(series, folder, cancel), None,
                                      'game')
        self.clip_jobs[series['id']] = job['id']
        return {'job': job}

    def _shoot_python(self, series, folder, cancel):
        output = self._new_file(series['id'])
        result = self.tools.film(folder, output, self.studio.media.ffmpeg, None, CLIP_SECONDS, seed=0, cancel=cancel)
        if not result.get('ok') or not output.is_file():
            output.unlink(missing_ok=True)
            raise Invalid('내 게임을 찍지 못했어요.')
        return self._hang(output, False, '')

    def play(self, series_id, data):
        """Open a Python series' game in its own window, played with the real keyboard. Only when pressed; one at a time.
        With a projectId and sceneId the game starts where that scene was filmed, with the same seed."""
        data = data if isinstance(data, dict) else {}
        series = self.studio.series.get(series_id)
        if game_kind(series) != 'python':
            raise Invalid('간단한 게임 시리즈에서만 해 볼 수 있어요.')
        folder = self._python_game(series)
        scene, seed = None, 0
        if data.get('projectId') or data.get('sceneId'):
            project = self.studio.store.get(data.get('projectId'))
            index = next((i for i, s in enumerate(project.get('scenes') or []) if s['id'] == data.get('sceneId')), None)
            if index is None or (self.studio.series.of_project(project) or {}).get('id') != series['id']:
                raise Invalid('장면을 찾지 못했어요.')
            record = ((project.get('production') or {}).get('scenes') or {}).get(data['sceneId']) or {}
            seconds = record.get('demoSeconds') or self.studio.assembly.capture_seconds(project, data['sceneId'])
            scene, seed = scene_payload(project, data['sceneId'], seconds), index + 1
        with self.play_lock:  # a double press must not open two windows
            if self.window is not None and self.window.poll() is None:
                raise Invalid('게임 창이 이미 열려 있어요')
            self.window = self.tools.play(folder, scene, seed=seed)
        return {'ok': True}

    def _new_file(self, series_id):
        """Where the series' next clip is written: never the name of a clip in place."""
        folder = self._folder(series_id)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = f'clip-{datetime.now():%Y%m%d-%H%M%S}'
        output, number = folder / f'{stamp}.mp4', 1
        while output.exists():  # a second clip within the same second must not write over the one in place
            number += 1
            output = folder / f'{stamp}-{number}.mp4'
        return output

    def _hang(self, output, ui_hidden, menu):
        """A complete file becomes the series' clip, and the clips before it go."""
        record = {'file': output.name, 'capturedAt': now(), 'uiHidden': ui_hidden, 'demoMenu': menu}
        atomic_json(output.parent / 'clip.json', record)
        for old in output.parent.glob('clip-*.mp4'):
            if old != output:
                try:
                    old.unlink()  # a clip the home TV is still playing stays (Windows); the next clip clears it
                except OSError:
                    pass
        return record

    def adopt(self, series_id, source_path, demo_menu=''):
        """Hang a clip that is already filmed (an accepted scene clip without the game's text) as the series' home
        clip: a copy, nothing is filmed. It rides on accepting a scene and must never fail that, so nothing gets
        out of here: False when nothing was hung, and the clip before stays."""
        output = None
        try:
            output = self._new_file(series_id)
            shutil.copyfile(Path(source_path), output)
            self._hang(output, True, demo_menu or '')
            return True
        except Exception:
            try:
                if output:
                    output.unlink(missing_ok=True)
            except OSError:
                pass
            return False

    def after_footage(self, project, progress, cancel):
        """One more home clip once an episode's cuts are filmed: the game has just changed. It rides on the job
        that filmed the cuts and must never fail it, so nothing gets out of here."""
        try:
            series = self.studio.series.of_project(project)
            if not series or not local_dir(series.get('gameProjectPath')) or cancel.is_set():
                return
            progress(.95, '홈 화면에 걸 내 게임 촬영 중')
            self._shoot(series, False, cancel)
        except Exception:
            pass

    def state(self):
        """What the home screen draws from. It must come back at once: no AI status, no fal totals, no look at the
        game's git state or the materials folder (the screen asks for those afterwards)."""
        series = self.studio.series.state()
        active = next((s for s in series['items'] if s['id'] == series['activeId']), None)
        game = None
        kind = game_kind(active)
        if kind == 'python':
            # No folder or capture package to look for: the app's own runner films and plays the game.
            has_game = (game_folder(self.studio.root, active['id']) / GAME_FILE).is_file()
            game = {'seriesId': active['id'], 'kind': kind, 'hasGame': has_game, 'folderOk': True, 'packageOk': True,
                    'clip': self._clip(active['id']), 'job': self._job(active['id'])}
        elif kind == 'unity':
            folder_ok = local_dir(active['gameProjectPath'])
            game = {'seriesId': active['id'], 'kind': kind, 'folderOk': folder_ok,
                    'packageOk': folder_ok and (unity_root(active['gameProjectPath']) / PACKAGE_JSON).is_file(),
                    'clip': self._clip(active['id']), 'job': self._job(active['id'])}
        return {'series': series, 'projects': self.studio.store.list(), 'game': game}

    def connect(self, data):
        """Turn a Unity game folder into the active series: the series that already uses this game, or a new one
        named after the game. Nothing else is asked."""
        path = data.get('path') if isinstance(data, dict) else None
        # The path rules are the series' own: a full path on this PC, never a network share.
        path = clean_series({'name': '-', 'gameProjectPath': path})['gameProjectPath']
        if not is_unity_project(path):
            raise Invalid(NOT_UNITY)
        series = self.studio.series
        existing = series.state()['items']
        same = next((s for s in existing if s.get('gameProjectPath') and not s['gameProjectPath'].startswith(NETWORK)
                     and _same_game(s['gameProjectPath'], path)), None)
        if same:
            series.activate(same['id'])
        else:
            series.create({'name': series_name(path, {s['name'] for s in existing}), 'description': DESCRIPTION,
                           'gameProjectPath': path})
        return {'created': not same, **self.state()}
