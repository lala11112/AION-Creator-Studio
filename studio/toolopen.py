"""Open what a refused start needs: this game's Unity editor or OBS, and show a finished file in Explorer.

What gets opened is always worked out here (the series' game folder, the installed editor, the export record),
never a path from a request. Nothing starts on its own: only a press on [유니티 열기] / [OBS 열기] / [📁 폴더 열기].
"""
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from .capture import _pid_image, unity_project_open, unity_root
from .production import process_running
from .store import Invalid

TOOLS = ('unity', 'obs')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
LAUNCH_TIMEOUT = 20   # seconds the launcher may take to start the tool and answer with its id
APP = Path(__file__).resolve().parents[1]   # the folder that holds the studio package (as pygame_game.APP)
VERSION = re.compile(r'[0-9A-Za-z._-]{1,40}')  # an editor version is a folder name: never a path
NO_GAME = '시리즈 설정에서 게임 프로젝트 폴더를 지정해 주세요.'
NO_VERSION = '게임 프로젝트의 유니티 버전을 읽지 못했어요. 유니티 허브에서 프로젝트를 열어 주세요.'
NO_OBS = '이 PC에서 OBS를 찾지 못했어요. OBS를 직접 켜 주세요.'
UNKNOWN = '열 수 없는 프로그램이에요.'


class ToolClosed(Invalid):
    """A refusal the screen can answer with a button: code says which (unity_closed, obs_missing...)."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def unity_version(root):
    """The editor version the project was saved with (ProjectSettings/ProjectVersion.txt), '' when unreadable."""
    try:
        text = (Path(root) / 'ProjectSettings' / 'ProjectVersion.txt').read_text(encoding='utf-8')
    except (OSError, ValueError):
        return ''
    for line in text.splitlines():
        if line.startswith('m_EditorVersion:'):
            value = line.split(':', 1)[1].strip()
            return value if VERSION.fullmatch(value) else ''
    return ''


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _editor_candidates(version, env):
    """Where Unity Hub puts an editor: its default folder, the folder set in the Hub, then editors it located."""
    found = []
    if env.get('ProgramFiles'):
        found.append(Path(env['ProgramFiles']) / 'Unity' / 'Hub' / 'Editor' / version / 'Editor' / 'Unity.exe')
    if env.get('APPDATA'):
        hub = Path(env['APPDATA']) / 'UnityHub'
        secondary = _read_json(hub / 'secondaryInstallPath.json')
        if isinstance(secondary, str) and secondary.strip():
            found.append(Path(secondary) / version / 'Editor' / 'Unity.exe')
        located = _read_json(hub / 'editors-v2.json')
        items = located.get('data') if isinstance(located, dict) else None
        for item in items if isinstance(items, list) else []:
            location = item.get('location') if isinstance(item, dict) and item.get('version') == version else None
            if isinstance(location, list) and location and isinstance(location[0], str):
                found.append(Path(location[0]))
    return found


def unity_editor(version, env=None, exists=os.path.isfile):
    """The Unity.exe of this version on this PC, or None."""
    if not version:
        return None
    env = os.environ if env is None else env
    return next((path for path in _editor_candidates(version, env) if exists(str(path))), None)


def _obs_folder():
    """OBS's install folder from the registry (the installer's default value), None when it is not there."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\OBS Studio') as key:
            return winreg.QueryValueEx(key, '')[0]
    except (OSError, ImportError):
        return None


def obs_exe(registry=None, env=None, exists=os.path.isfile):
    """obs64.exe on this PC: the installed folder first, then the default one. None when neither exists."""
    env = os.environ if env is None else env
    folder = (registry or _obs_folder)()
    candidates = [Path(folder) / 'bin' / '64bit' / 'obs64.exe'] if isinstance(folder, str) and folder else []
    if env.get('ProgramFiles'):
        candidates.append(Path(env['ProgramFiles']) / 'obs-studio' / 'bin' / '64bit' / 'obs64.exe')
    return next((path for path in candidates if exists(str(path))), None)


def launcher_command(args, cwd=None):
    """The short-lived launcher (studio/toolstart.py); the packaged engine has no .py on disk and runs it through launch.py."""
    head = [sys.executable, '--start-tool'] if getattr(sys, 'frozen', False) else [sys.executable, '-s', '-B', '-m',
                                                                                    'studio.toolstart']
    return [*head, cwd or '', *[str(a) for a in args]]


def launcher_folder():
    """The launcher's own working folder: from source `-m studio.toolstart` finds the package only in the app folder
    (the unpackaged desktop app starts the engine in .venv\\Scripts). The packaged launcher is the exe: no folder needed."""
    return None if getattr(sys, 'frozen', False) else str(APP)


def _run_launcher(command, cwd=None):
    return subprocess.run(command, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=LAUNCH_TIMEOUT,
                          creationflags=NO_WINDOW)


class Started:
    """A tool the launcher started: alive while its process id still belongs to a program of the tool's name."""

    def __init__(self, pid, image, lookup=_pid_image):
        self.pid, self.image, self.lookup = pid, image, lookup

    def poll(self):
        found = self.lookup(self.pid)
        return None if found and found.lower() == self.image.lower() else 0


def start_detached(args, cwd=None, run=None, lookup=None):
    """Start a program on its own through the launcher, so the engine is never its parent (a closing app's
    `taskkill /T` on the engine leaves it running). Raises OSError when it could not be started, as Popen does."""
    args = [str(a) for a in args]
    try:
        done = (run or _run_launcher)(launcher_command(args, cwd), launcher_folder())  # cwd stays the tool's own
    except subprocess.TimeoutExpired as exc:
        raise OSError(f'{Path(args[0]).name}: no answer from the launcher') from exc
    reason = (done.stderr or b'').decode('utf-8', 'replace').strip()
    try:
        pid = int((done.stdout or b'').split()[0]) if done.returncode == 0 else 0
    except (ValueError, IndexError):
        pid = 0
    if pid <= 0:
        raise OSError(reason or f'{Path(args[0]).name}: the launcher failed ({done.returncode})')
    return Started(pid, Path(args[0]).name, lookup or _pid_image)


def reveal_command(path):
    return f'explorer /select,"{path}"'


def reveal_file(path, opener=None):
    """Show the file selected in Explorer. Explorer exits with 1 even when it worked, so its code is not read."""
    (opener or (lambda target: subprocess.Popen(reveal_command(target))))(path)


class ToolOpener:
    """Starts the editor (per game folder) or OBS once: while the program it started is still loading, a second press
    starts nothing."""

    def __init__(self, studio):
        self.studio = studio
        self.started = {}
        self.lock = threading.Lock()

    def open(self, project_id, tool, starter=None):
        if not isinstance(tool, str) or tool not in TOOLS:
            raise ToolClosed(UNKNOWN, 'tool_unknown')
        project = self.studio.store.get(project_id)
        starter = starter or start_detached
        with self.lock:
            return self._unity(project, starter) if tool == 'unity' else self._obs(starter)

    def _alive(self, tool):
        process = self.started.get(tool)
        return process is not None and process.poll() is None

    def _unity(self, project, starter):
        game = self.studio.series_setting(project, 'gameProjectPath')
        if not game or not Path(game).is_dir():
            raise ToolClosed(NO_GAME, 'no_game')
        # The same folder and check as the build's start refusal, so "open" means the same in both places.
        root = unity_root(game)
        if unity_project_open(root):
            return {'tool': 'unity', 'state': 'running'}
        # One editor per game folder: an editor still loading series A's game must not stop series B's from starting.
        key = ('unity', str(root))
        if not self._alive(key):
            version = unity_version(root)
            editor = unity_editor(version) if version else None
            if not editor:
                raise ToolClosed(f'이 PC에서 유니티 {version}을 찾지 못했어요. 유니티 허브에서 프로젝트를 열어 주세요.'
                                 if version else NO_VERSION, 'editor_missing')
            self.started[key] = starter([str(editor), '-projectPath', str(root)])
        return {'tool': 'unity', 'state': 'starting'}

    def _obs(self, starter):
        if process_running('obs64.exe'):
            return {'tool': 'obs', 'state': 'running'}
        if not self._alive('obs'):
            exe = obs_exe()
            if not exe:
                raise ToolClosed(NO_OBS, 'obs_missing')
            # OBS looks for its locale files next to itself and stops with an error when started elsewhere.
            self.started['obs'] = starter([str(exe)], cwd=str(exe.parent))
        return {'tool': 'obs', 'state': 'starting'}
