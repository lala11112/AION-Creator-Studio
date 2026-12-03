"""The home screen's own engine side: a light state reply, connecting a game, and the clip the home TV plays."""
import json
import os
import re
from pathlib import Path

from .capture import unity_root
from .series_store import LIMITS, clean_series
from .store import Invalid

PACKAGE_JSON = Path('Packages') / 'com.haijak.aion-capture' / 'package.json'
DESCRIPTION = '게임을 만드는 과정을 한 편씩 영상으로 남겨요.'
NOT_UNITY = '유니티 게임 폴더가 아니에요. Assets 폴더가 있는 곳을 골라 주세요.'
NETWORK = ('\\', '//')


def local_dir(path):
    """True when path is a folder on this PC. A network path is refused by its spelling alone: merely opening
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


class HomeService:
    def __init__(self, studio, tools=None):
        self.studio = studio
        self.tools = tools

    def state(self):
        """What the home screen draws from. It must come back at once: no AI status, no fal totals, no look at the
        game's git state or the materials folder (the screen asks for those afterwards)."""
        series = self.studio.series.state()
        active = next((s for s in series['items'] if s['id'] == series['activeId']), None)
        game = None
        if active and active.get('gameProjectPath'):
            folder_ok = local_dir(active['gameProjectPath'])
            game = {'seriesId': active['id'], 'folderOk': folder_ok,
                    'packageOk': folder_ok and (unity_root(active['gameProjectPath']) / PACKAGE_JSON).is_file(),
                    'clip': None, 'job': None}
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
