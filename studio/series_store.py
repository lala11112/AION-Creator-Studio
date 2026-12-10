"""Series: what a run of episodes is about and where its files live.

A series may connect a Unity game project (AI game work, automatic capture, OBS) or none: then every cut is a
file recorded on another computer, a phone or a camera and brought in through the series' materials folder.
Episodes carry their series id; an episode made before series existed belongs to the default series.
"""
import copy
import json
import shutil
import threading
from pathlib import Path

from .store import Invalid, atomic_json, identifier, now, uid
from .unitypackage import clean_ids

LIMITS = {'name': 40, 'description': 600, 'creatorName': 20, 'gameProjectPath': 1024, 'styleDocPath': 1024,
          'materialsPath': 1024, 'mediaRoot': 1024, 'obsScene': 120}
LABELS = {'name': '시리즈 이름', 'description': '시리즈 설명', 'creatorName': '내 이름', 'gameProjectPath': '게임 프로젝트 폴더',
          'styleDocPath': '채널 스타일 문서', 'materialsPath': '자료 폴더', 'mediaRoot': '미디어 폴더', 'obsScene': 'OBS 장면'}
PATHS = ('gameProjectPath', 'styleDocPath', 'materialsPath', 'mediaRoot')
MAX_SERIES = 30
DEFAULT_CREATOR = '하이작'
# The series this app was built around: kept for episodes and settings from before series existed.
LEGACY_NAME = '소울라이크 시리즈'
LEGACY_DESCRIPTION = '하이작이 AI와 함께 유니티 소울라이크 게임 하나를 만들어 가는 과정을 담는 시리즈예요.'
LEGACY_KEYS = ('gameProjectPath', 'styleDocPath', 'mediaRoot', 'obsScene')
# '' no game, 'python' a simple game the AI writes as one file, 'unity' a connected Unity project.
GAME_KINDS = ('', 'python', 'unity')
# What a series lets the AI do by default, asked when the series is made: aiEdit (sound and screen effects the AI
# places in the finished video), aiFinish (the YouTube finish: Shorts, thumbnail, music) and useFal (paid fal.ai
# requests: 3D models, sounds, pictures). Absent: the app's own settings decide, as before these existed.
AI_FLAGS = ('aiEdit', 'aiFinish', 'useFal')


def game_kind(series):
    """A series with a game folder is a Unity series (also one from before gameKind existed)."""
    series = series or {}
    if series.get('gameProjectPath'):
        return 'unity'
    return 'python' if series.get('gameKind') == 'python' else ''


def clean_series(values, base=None):
    """Validated series fields: text limits, a speaker-safe creator name, local absolute paths only."""
    if not isinstance(values, dict):
        raise Invalid('시리즈 정보를 확인해 주세요.')
    series = dict(base or {})
    for key, limit in LIMITS.items():
        if key not in values:
            continue
        value = values[key] if values[key] is not None else ''
        if not isinstance(value, str) or len(value.strip()) > limit:
            raise Invalid(f'{LABELS[key]}은(는) {limit}자 안으로 써 주세요.')
        series[key] = value.strip()
    if 'gameKind' in values:
        if not isinstance(values['gameKind'], str) or values['gameKind'] not in GAME_KINDS:
            raise Invalid('시리즈 종류를 확인해 주세요.')
        series['gameKind'] = values['gameKind']
    if series.get('gameKind') == 'python':
        # As when the Unity box is unticked: no folder, no OBS scene. The game files and episodes stay.
        series.update(gameProjectPath='', obsScene='')
    if 'assetPacks' in values:
        # Asset Store packages already downloaded on this PC, put into the Unity game before a scene is built.
        series['assetPacks'] = clean_ids(values['assetPacks'])
    if 'clipUi' in values:
        # Whether scene clips are filmed with the game's own UI (health bars, combo counters) on screen.
        if not isinstance(values['clipUi'], bool):
            raise Invalid('장면 영상에 게임 화면 글자를 보일지 확인해 주세요.')
        series['clipUi'] = values['clipUi']
    for key in AI_FLAGS:
        if key not in values:
            continue
        if values[key] is None:
            series.pop(key, None)      # back to the app's own settings
        elif not isinstance(values[key], bool):
            raise Invalid('시리즈의 AI 기본 설정을 확인해 주세요.')
        else:
            series[key] = values[key]
    if not series.get('name'):
        raise Invalid('시리즈 이름을 써 주세요.')
    series['creatorName'] = series.get('creatorName') or DEFAULT_CREATOR
    if any(c in series['creatorName'] for c in '[]\r\n'):
        raise Invalid('내 이름에는 대괄호나 줄바꿈을 쓸 수 없어요. 대본에서 [내 이름]으로 쓰여요.')
    for key in PATHS:
        value = series.get(key) or ''
        # Never a network share: merely opening \\host\share makes Windows sign in to that host.
        if value and (value.startswith(('\\\\', '//')) or not Path(value).is_absolute()):
            raise Invalid(f'{LABELS[key]}는 이 PC의 전체 경로로 써 주세요(예: D:\\자료). 네트워크 공유 경로는 쓸 수 없어요. '
                          '다른 PC의 파일은 구글 드라이브·OneDrive 같은 동기화 폴더나 USB로 가져와요.')
        series[key] = value
    return series


def settings_for(settings, series):
    """The app's settings as one series sets them: its AI defaults win over the switches in the settings dialog."""
    out, series = dict(settings or {}), series or {}
    if isinstance(series.get('aiEdit'), bool):
        out.update(fxSound=series['aiEdit'], fxScreen=series['aiEdit'])
    if isinstance(series.get('aiFinish'), bool):
        out['videoFinish'] = series['aiFinish']
    return out


def uses_fal(series):
    """Whether the series offers paid fal.ai work first. A series never asked (older ones) does, as before."""
    return (series or {}).get('useFal') is not False


class SeriesStore:
    def __init__(self, root, settings=None, has_projects=lambda: False):
        self.path = Path(root) / 'series.json'
        self.lock = threading.RLock()
        with self.lock:
            if not self.path.exists():
                self._migrate(settings or {}, has_projects)

    def _migrate(self, settings, has_projects):
        """First run with series: earlier settings and episodes become the game series they were made for."""
        legacy = {key: settings.get(key) or '' for key in LEGACY_KEYS}
        data = {'activeId': None, 'defaultId': None, 'items': []}
        if any(legacy.values()) or has_projects():
            stamp = now()
            series = {'id': uid(), 'name': LEGACY_NAME, 'description': LEGACY_DESCRIPTION,
                      'creatorName': DEFAULT_CREATOR, 'materialsPath': '', **legacy, 'createdAt': stamp, 'updatedAt': stamp}
            data = {'activeId': series['id'], 'defaultId': series['id'], 'items': [series]}
        atomic_json(self.path, data)

    def _read(self):
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or not isinstance(data.get('items'), list):
                raise ValueError('invalid series file')
        except FileNotFoundError:
            data = {}
        except ValueError:
            # Keep the damaged file for a look; the app keeps working with no series until one is made again.
            shutil.copy2(self.path, self.path.with_name(f'series-damaged-{uid()}.json'))
            data = {}
        items = [s for s in data.get('items') or [] if isinstance(s, dict) and isinstance(s.get('id'), str)]
        return {'activeId': data.get('activeId'), 'defaultId': data.get('defaultId'), 'items': items}

    def state(self):
        with self.lock:
            data = self._read()
            ids = {s['id'] for s in data['items']}
            if data['activeId'] not in ids:
                data['activeId'] = data['items'][0]['id'] if data['items'] else None
            return copy.deepcopy(data)

    def get_or_none(self, series_id):
        if not series_id:
            return None
        return next((copy.deepcopy(s) for s in self._read()['items'] if s['id'] == series_id), None)

    def get(self, series_id):
        series = self.get_or_none(series_id)
        if not series:
            raise Invalid('시리즈를 찾지 못했어요. 시리즈 화면에서 다시 골라 주세요.')
        return series

    def active(self):
        state = self.state()
        return self.get_or_none(state['activeId'])

    def of_project(self, project):
        """The episode's series; one made before series existed belongs to the default series (None if none)."""
        with self.lock:
            data = self._read()
            wanted = (project or {}).get('seriesId') or data['defaultId']
            return next((copy.deepcopy(s) for s in data['items'] if s['id'] == wanted), None)

    def create(self, values):
        with self.lock:
            data = self._read()
            if len(data['items']) >= MAX_SERIES:
                raise Invalid(f'시리즈는 {MAX_SERIES}개까지 만들 수 있어요.')
            stamp = now()
            series = {'id': uid(), **clean_series(values), 'createdAt': stamp, 'updatedAt': stamp}
            if any(s['name'] == series['name'] for s in data['items']):
                raise Invalid('같은 이름의 시리즈가 이미 있어요. 다른 이름을 써 주세요.')
            data['items'].append(series)
            data['activeId'] = series['id']
            data['defaultId'] = data['defaultId'] or series['id']
            atomic_json(self.path, data)
            return copy.deepcopy(series)

    def update(self, series_id, values):
        identifier(series_id)
        with self.lock:
            data = self._read()
            current = next((s for s in data['items'] if s['id'] == series_id), None)
            if not current:
                raise Invalid('시리즈를 찾지 못했어요. 시리즈 화면에서 다시 골라 주세요.')
            updated = {**clean_series(values, current), 'id': series_id, 'updatedAt': now()}
            if any(s['name'] == updated['name'] and s['id'] != series_id for s in data['items']):
                raise Invalid('같은 이름의 시리즈가 이미 있어요. 다른 이름을 써 주세요.')
            current.clear()
            current.update(updated)
            atomic_json(self.path, data)
            return copy.deepcopy(updated)

    def activate(self, series_id):
        identifier(series_id)
        with self.lock:
            data = self._read()
            if not any(s['id'] == series_id for s in data['items']):
                raise Invalid('시리즈를 찾지 못했어요. 시리즈 화면에서 다시 골라 주세요.')
            data['activeId'] = series_id
            atomic_json(self.path, data)
            return self.state()
