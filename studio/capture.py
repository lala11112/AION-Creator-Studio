"""File mailbox to the AION capture package inside the Unity editor.

AION drops a request JSON in <game>/AionCapture/inbox; the editor package records with Unity Recorder and writes
outbox/<id>.json. A request nobody picked up in time moves to cancelled/ so a late editor never records it.
"""
import ctypes
import json
import os
import subprocess
import time
from pathlib import Path

from .store import CUT_CAMERAS, Invalid, atomic_json, now, uid

SIZE = (1920, 1080)
DEMO_MENU_PREFIX = '하이작/'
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


def _box(game_path, name):
    return unity_root(game_path) / 'AionCapture' / name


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
    if menu and (not isinstance(menu, str) or not menu.startswith(DEMO_MENU_PREFIX) or len(menu) > 120 or '\n' in menu):
        raise Invalid('자동 시연 메뉴는 하이작/ 아래 메뉴만 쓸 수 있어요.')
    request_id = uid()
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    atomic_json(_box(game_path, 'inbox') / f'{request_id}.json',
                {'id': request_id, 'kind': 'capture', 'scene': request.get('scene') or '', 'camera': request['camera'],
                 'seconds': float(seconds), 'width': SIZE[0], 'height': SIZE[1], 'fps': FPS, 'output': output,
                 'demoMenu': menu, 'createdAt': now(), **({'hideUi': True} if request.get('hideUi') else {})})
    return request_id


def submit_tests(game_path):
    """Ask the editor to run the project's EditMode then PlayMode tests; the result arrives in the outbox."""
    if not game_path or not Path(game_path).is_dir():
        raise Invalid('게임 프로젝트 폴더를 고급 설정에서 지정해 주세요.')
    request_id = uid()
    atomic_json(_box(game_path, 'inbox') / f'{request_id}.json', {'id': request_id, 'kind': 'tests', 'createdAt': now()})
    return request_id


def wait_capture(game_path, request_id, timeout=120, cancel=None, poll=.5):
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
