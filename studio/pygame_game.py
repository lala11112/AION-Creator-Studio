"""Parent side of the simple pygame games: the game folder, kept versions, and starting the runner child."""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .fonts import BUNDLED
from .pygame_safety import read_title
from .store import Invalid, atomic_json, identifier, now, uid

GAME_FILE = 'game.py'
KEEP_VERSIONS = 20
CHECK_SECONDS = 3
MAX_SECONDS = 30
CHECK_TIMEOUT = 60
FILM_TIMEOUT = 240
PLAY_LIMIT = 1800
FAILED = '게임이 실행되지 않았어요.'

APP = Path(__file__).resolve().parents[1]
FONT = BUNDLED / 'Pretendard-Regular.ttf'
VERSION = re.compile(r'game-(\d{8}-\d{6})(?:-(\d+))?\.py')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def game_folder(root, series_id):
    return Path(root) / 'pygames' / identifier(series_id)


def read_game(folder):
    path = Path(folder) / GAME_FILE
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def _write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.' + uid() + '.tmp')
    try:
        with temporary.open('wb') as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_game(folder, code):
    _write_bytes(Path(folder) / GAME_FILE, code.encode('utf-8'))


def change_id(folder):
    path = Path(folder) / GAME_FILE
    return 'py-' + hashlib.sha256(path.read_bytes()).hexdigest()[:12] if path.is_file() else None


def game_title(code):
    return read_title(code)


def _order(name):
    stamp, number = VERSION.fullmatch(name).groups()
    return stamp, int(number or 1)


def keep_version(folder):
    folder = Path(folder)
    source = folder / GAME_FILE
    if not source.is_file():
        return None
    versions = folder / 'versions'
    versions.mkdir(parents=True, exist_ok=True)
    names = [p.name for p in versions.iterdir() if VERSION.fullmatch(p.name)]
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    number = max((_order(n)[1] for n in names if _order(n)[0] == stamp), default=0) + 1
    name = f'game-{stamp}.py' if number == 1 else f'game-{stamp}-{number}.py'
    _write_bytes(versions / name, source.read_bytes())
    for old in sorted(names + [name], key=_order)[:-KEEP_VERSIONS]:
        (versions / old).unlink(missing_ok=True)
    return name


def restore_version(folder, name):
    folder = Path(folder)
    if name is None:
        (folder / GAME_FILE).unlink(missing_ok=True)
        return
    if not isinstance(name, str) or not VERSION.fullmatch(name):
        raise Invalid('잘못된 게임 보관 파일이에요.')
    _write_bytes(folder / GAME_FILE, (folder / 'versions' / name).read_bytes())


def _history(folder):
    try:
        items = json.loads((Path(folder) / 'history.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return items if isinstance(items, list) else []


def add_summary(folder, ref, summary):
    atomic_json(Path(folder) / 'history.json', _history(folder) + [{'at': now(), 'ref': ref, 'summary': summary}])


def drop_summary(folder, ref):
    atomic_json(Path(folder) / 'history.json', [i for i in _history(folder) if not isinstance(i, dict) or i.get('ref') != ref])


def summaries(folder, limit=10):
    return [i['summary'] for i in reversed(_history(folder)) if isinstance(i, dict) and isinstance(i.get('summary'), str)][:limit]


def runner_command(args):
    if getattr(sys, 'frozen', False):   # the packaged engine (launch.py --pyrunner)
        return [sys.executable, '--pyrunner', *args]
    return [sys.executable, '-s', '-B', '-m', 'studio.pygame_runner', *args]


def _environment(headless):
    env = {k: os.environ[k] for k in ('SYSTEMROOT', 'PATH', 'TEMP', 'TMP') if k in os.environ}
    env.update(PYTHONHASHSEED='0', PYTHONUTF8='1', PYGAME_HIDE_SUPPORT_PROMPT='1', SDL_AUDIODRIVER='dummy')
    if headless:
        env['SDL_VIDEODRIVER'] = 'dummy'
    return env


def _args(mode, folder, scene, seconds, seed, frame_delay=0):
    """The runner's arguments and the scene file written for this run (None without a scene). Each run has a file of
    its own: a ▶ 해보기 pressed during a check or a film must not replace the scene that run is about to read."""
    folder = Path(folder).resolve()
    args = [mode, '--game', str(folder), '--seconds', str(seconds), '--seed', str(int(seed)), '--font', str(FONT)]
    path = None
    if scene is not None:
        path = folder / '.runner' / f'scene-{uuid.uuid4().hex}.json'
        atomic_json(path, scene)
        args += ['--scene', str(path)]
    if frame_delay:
        args += ['--frame-delay', str(frame_delay)]
    return args, path


def _drop_scene(path):
    if path is not None:
        path.unlink(missing_ok=True)


def _start(args, headless, stderr=subprocess.PIPE, stdout=subprocess.PIPE):
    return subprocess.Popen(runner_command(args), cwd=str(APP), env=_environment(headless), stdin=subprocess.DEVNULL,
                            stdout=stdout, stderr=stderr, creationflags=NO_WINDOW)


def _result(error, detail=''):
    return {'ok': False, 'frames': 0, 'seconds': 0.0, 'still': [], 'driver': '', 'error': error, 'detail': detail}


def _wait(process, timeout, cancel):
    deadline = time.monotonic() + timeout
    while True:
        stop = 'cancelled' if cancel is not None and cancel.is_set() else 'timeout' if time.monotonic() >= deadline else ''
        if stop:
            process.kill()
            process.communicate()
            return _result(stop)
        try:
            out, err = process.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            continue
    lines = out.decode('utf-8', 'replace').strip().splitlines()
    try:
        result = json.loads(lines[-1])
    except (IndexError, ValueError):
        result = None
    if not isinstance(result, dict):
        return _result('crashed', err.decode('utf-8', 'replace')[-4000:])
    return result


def _seconds(seconds):
    return max(1, min(MAX_SECONDS, seconds))


def check_game(folder, scene=None, seconds=CHECK_SECONDS, seed=0, cancel=None, frame_delay=0):
    args, path = _args('check', folder, scene, _seconds(seconds), seed, frame_delay)
    try:
        return _wait(_start(args, True), CHECK_TIMEOUT, cancel)
    finally:
        _drop_scene(path)


def _remove(path):
    # ffmpeg may still be closing the file for a moment after the runner was stopped.
    for _ in range(25):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.2)


def film_game(folder, output, ffmpeg, scene=None, seconds=8, seed=0, cancel=None, frame_delay=0):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name(output.name + '.part')
    _remove(part)
    args, path = _args('film', folder, scene, _seconds(seconds), seed, frame_delay)
    try:
        result = _wait(_start(args + ['--out', str(part), '--ffmpeg', str(ffmpeg)], True), FILM_TIMEOUT, cancel)
    finally:
        _drop_scene(path)
    if result.get('ok') and part.is_file():
        os.replace(part, output)
        result['output'] = str(output)
    else:
        result['ok'] = False
        _remove(part)
        result['output'] = ''
    return result


_last_play = None  # the last play's scene file: nothing waits for a play window to close


def play_game(folder, scene=None, seed=0, headless_frames=None):
    # Only one play window runs at a time (home.play's lock), so the last play's scene file can go now.
    global _last_play
    _drop_scene(_last_play)
    args, _last_play = _args('play', folder, scene, PLAY_LIMIT, seed)
    if headless_frames is not None:
        args += ['--frames', str(int(headless_frames))]
        return _start(args, True, subprocess.DEVNULL)  # the caller reads the result line on stdout
    # Nobody reads the window's output: a pipe would fill and freeze a game that prints every frame.
    return _start(args, False, subprocess.DEVNULL, subprocess.DEVNULL)
