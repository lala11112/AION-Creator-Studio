"""Filming and tests inside the Unity editor, asked for in one of two ways.

The AION capture package (a game that has it): AION drops a request JSON in <game>/AionCapture/inbox; the editor
package records with Unity Recorder and writes outbox/<id>.json. A request nobody picked up in time moves to
cancelled/ so a late editor never records it.

The Unity CLI (a game without that package but with Unity's Pipeline package, as a project the app made has):
the same request is carried out by commands to the open Editor (unity_drive.py) while wait_capture waits.
"""
import ctypes
import json
import os
import subprocess
import time
from pathlib import Path

from . import unity_drive
from .store import CUT_CAMERAS, Invalid, atomic_json, now, uid

SIZE = (1920, 1080)
TALL_SIZE = (1080, 1920)   # the same demo filmed upright, for the Shorts (build._film)
PACKAGE_JSON = Path('Packages') / 'com.haijak.aion-capture' / 'package.json'
# A demo is a menu item under one of these, and nothing else is ever run for a capture. 하이작/ is the first game's;
# 딸깍/ is what a project the app made is told to use (unity_project.py).
DEMO_MENU_PREFIXES = ('하이작/', '딸깍/')
DEMO_MENU_PREFIX = DEMO_MENU_PREFIXES[0]
FPS = 60
MAX_SECONDS = 30
SCENE_CLIP_SECONDS = 8  # the shortest clip of a scene's demo; what demos from before clips followed the lines were made for
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def unity_root(game_path):
    """The Unity project folder: the game folder itself, or its Game/ subfolder."""
    game = Path(game_path)
    if not (game / 'Assets').is_dir() and (game / 'Game' / 'Assets').is_dir():
        return game / 'Game'
    return game


def _pid_image(pid):
    try:
        done = subprocess.run(['tasklist', '/FI', f'PID eq {int(pid)}', '/FO', 'CSV', '/NH'], capture_output=True,
                              timeout=10, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    line = (done.stdout or b'').strip().split(b'\n')[0]
    return line.split(b',')[0].strip(b'"').decode('ascii', 'replace') if line.startswith(b'"') else None


def unity_project_open(root, pid_image=_pid_image):
    """True only while a live Unity editor holds this project (Library/EditorInstance.json names its process)."""
    try:
        pid = json.loads((Path(root) / 'Library' / 'EditorInstance.json').read_text(encoding='utf-8'))['process_id']
    except (OSError, ValueError, KeyError, TypeError):
        return False
    image = pid_image(pid)
    return bool(image) and image.lower() == 'unity.exe'


def unity_window_minimized(root):
    """True when this project's editor window is minimized (OBS then records black), None when unknown."""
    if os.name != 'nt':
        return None
    try:
        pid = json.loads((Path(root) / 'Library' / 'EditorInstance.json').read_text(encoding='utf-8'))['process_id']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if owner.value == pid and name.value == 'UnityContainerWndClass' and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    user32.EnumWindows(visit, None)
    return bool(user32.IsIconic(found[0])) if found else None


def demo_menu_ok(menu):
    """A menu path a capture may run: under a demo prefix, one line, not long."""
    return isinstance(menu, str) and menu.startswith(DEMO_MENU_PREFIXES) and len(menu) <= 120 and '\n' not in menu


def demo_prefix(game_path):
    """The prefix a new demo menu of this game goes under: the one its demos already use, else 딸깍/."""
    try:
        for path in (unity_root(game_path) / 'Assets').rglob('*.cs'):
            if f'MenuItem("{DEMO_MENU_PREFIXES[0]}' in path.read_text(encoding='utf-8', errors='replace'):
                return DEMO_MENU_PREFIXES[0]
    except OSError:
        pass
    return DEMO_MENU_PREFIXES[1]


def film_way(game_path):
    """How this game is filmed and tested: 'package' (the AION capture package), 'cli' (the Unity CLI) or None."""
    if not game_path or not Path(game_path).is_dir():
        return None
    root = unity_root(game_path)
    if (root / PACKAGE_JSON).is_file():
        return 'package'
    return 'cli' if unity_drive.can_drive(root) else None


_DRIVEN = {}   # request id -> the request, for a game driven through the Unity CLI: carried out by wait_capture


def _box(game_path, name):
    return unity_root(game_path) / 'AionCapture' / name


def _post(game_path, request):
    """Hand a request over: into the package's inbox, or kept for wait_capture to carry out through the CLI."""
    if film_way(game_path) == 'cli':
        _DRIVEN[request['id']] = request
    else:
        atomic_json(_box(game_path, 'inbox') / f'{request["id"]}.json', request)
    return request['id']


def submit_capture(game_path, request):
    if not game_path or not Path(game_path).is_dir():
        raise Invalid('게임 프로젝트 폴더를 고급 설정에서 지정해 주세요.')
    seconds = request.get('seconds')
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 1 <= seconds <= MAX_SECONDS:
        raise Invalid(f'촬영 길이는 1~{MAX_SECONDS}초로 정해 주세요.')
    if request.get('camera') not in CUT_CAMERAS:
        raise Invalid('카메라 프리셋을 다시 골라 주세요.')
    output = request.get('output')
    if not isinstance(output, str) or not Path(output).is_absolute():
        raise Invalid('촬영 파일을 저장할 위치가 올바르지 않아요.')
    menu = request.get('demoMenu') or ''
    if menu and not demo_menu_ok(menu):
        raise Invalid('자동 시연 메뉴는 하이작/ 또는 딸깍/ 아래 메뉴만 쓸 수 있어요.')
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    size = TALL_SIZE if tuple(request.get('size') or ()) == TALL_SIZE else SIZE
    return _post(game_path, {'id': uid(), 'kind': 'capture', 'scene': request.get('scene') or '', 'camera': request['camera'],
                             'seconds': float(seconds), 'width': size[0], 'height': size[1], 'fps': FPS, 'output': output,
                             'demoMenu': menu, 'createdAt': now(), **({'hideUi': True} if request.get('hideUi') else {})})


def submit_tests(game_path):
    """Ask the editor to run the project's EditMode then PlayMode tests; the result arrives in the outbox."""
    if not game_path or not Path(game_path).is_dir():
        raise Invalid('게임 프로젝트 폴더를 고급 설정에서 지정해 주세요.')
    return _post(game_path, {'id': uid(), 'kind': 'tests', 'createdAt': now()})


def wait_capture(game_path, request_id, timeout=120, cancel=None, poll=.5):
    driven = _DRIVEN.pop(request_id, None)
    if driven is not None:
        root = unity_root(game_path)
        if driven['kind'] == 'tests':
            return unity_drive.run_tests(root, timeout=timeout, cancel=cancel)
        return unity_drive.film(root, driven, timeout=timeout, cancel=cancel)
    result_path = _box(game_path, 'outbox') / f'{request_id}.json'
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cancel is not None and cancel.is_set():
            break
        if result_path.exists():
            try:
                return json.loads(result_path.read_text(encoding='utf-8'))
            except ValueError:
                pass  # the editor may still be writing it
        time.sleep(poll)
    pending = _box(game_path, 'inbox') / f'{request_id}.json'
    target = _box(game_path, 'cancelled') / pending.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if pending.exists():
        pending.replace(target)
    else:
        # Unity already claimed it (working/); the runner stops when it sees this marker.
        atomic_json(target, {'id': request_id, 'cancelledAt': now()})
    if cancel is not None and cancel.is_set():
        raise Invalid('촬영을 취소했어요.')
    raise Invalid('유니티가 응답하지 않아요. 유니티에서 게임 프로젝트를 열어 주세요.')


def register_capture(store, project_id, result):
    if not result.get('ok') or not result.get('output'):
        raise Invalid('촬영에 실패했어요: ' + (result.get('error') or '원인을 알 수 없어요.'))
    asset, _ = store.import_asset(project_id, Path(result['output']),
                                  {'capture': {k: result.get(k) for k in ('id', 'frames', 'unityVersion', 'recorderVersion')}})
    return asset
