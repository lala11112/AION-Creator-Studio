"""A new Unity project from one press: the Unity CLI makes it, and it becomes the series in use.

Only when the Unity CLI (`unity`) is on this PC; without it the screen keeps asking for a game folder. The screen asks
for the project's name, a starter project (a template), an Editor version and the folder to put it in. Nothing is
downloaded: only Editors on this PC and the templates installed for each are offered, and a request may name only what
options() listed. The command is fixed in this file (read from `unity projects create --help`, CLI 1.3.0):
  unity projects create <name> --output-dir <folder> --editor-version <version> --template <id> --no-cloud --json
(--path instead of --output-dir on a CLI from before the option was renamed.) It makes <folder>/<name> and adds it
to the Unity Hub's list; it does not open the Editor. About a minute.

The CLI also gives the new project Unity's Pipeline package (com.unity.pipeline). That package is what lets the CLI,
and the MCP server inside it (`unity mcp`), drive the Editor: the AI that fixes the game works through it (agent.py).
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import ai_router
from .home import NETWORK, is_unity_project
from .store import Invalid, atomic_json
from . import unity_project
from .subscriptions import NO_WINDOW, _stop_tree
from .unity_drive import PIPELINE, has_pipeline, unity_exe   # noqa: F401 (kept here for the modules that import them)

KIND = 'unity-create'
RESOURCE = 'unity-create'   # one project at a time
LIST_SECONDS = 30
CREATE_LIMIT = 900
USUAL_SECONDS = 80          # what `projects create` took on a usual PC; the bar follows it
CACHE_SECONDS = 60
NAME_LIMIT = 60
PIPELINE_SECONDS = 120
VERSION = re.compile(r'\d+\.\d+\.\d+[a-z]\d+')
BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
# The starter projects a beginner picks between, in the order shown; any other installed template keeps Unity's name.
TEMPLATES = {
    'com.unity.template.universal-2d': ('2D', '평면 게임'),
    'com.unity.template.2d': ('2D', '평면 게임'),
    'com.unity.template.urp-blank': ('3D', '입체 게임'),
    'com.unity.template.3d': ('3D', '입체 게임'),
    'com.unity.template.hdrp-blank': ('3D 고화질', '사실적인 그래픽'),
}
NO_CLI = '이 PC에서 유니티 CLI를 찾지 못했어요. 이미 만든 게임 폴더를 골라 주세요.'
NO_EDITOR = '이 PC에 설치된 유니티 에디터가 없어요. 유니티 허브에서 에디터를 설치한 뒤 다시 눌러 주세요.'
BUSY = '유니티 프로젝트를 만드는 중이에요. 끝난 뒤에 눌러 주세요.'
STOPPED = '프로젝트 만들기를 멈췄어요.'
FAILED = '유니티가 프로젝트를 만들지 못했어요.'
NAME_EMPTY = '프로젝트 이름을 써 주세요.'
NAME_LONG = f'프로젝트 이름은 {NAME_LIMIT}자 안으로 써 주세요.'
NAME_CHARS = '프로젝트 이름에는 \\ / : * ? " < > | 를 쓸 수 없어요.'
NAME_EDGE = '프로젝트 이름은 글자나 숫자로 시작하고, 점이나 빈칸으로 끝나지 않게 써 주세요.'
NAME_RESERVED = '이 이름은 Windows가 쓰는 이름이라 폴더로 만들 수 없어요. 다른 이름으로 써 주세요.'
PICK_AGAIN = '유니티 버전과 기본 프로젝트를 다시 골라 주세요.'
FOLDER_BAD = '만들 위치는 이 PC의 전체 경로로 써 주세요(예: D:\\게임). 네트워크 공유 경로는 쓸 수 없어요.'
FOLDER_FILE = '만들 위치가 폴더가 아니에요. 다른 곳을 골라 주세요.'
EXISTS = '그 위치에 같은 이름의 폴더가 이미 있어요. 다른 이름으로 써 주세요.'

# Tests and the practice server: when set, the Unity CLI is never started and only this is called:
# options() -> {'versions': [version, ...], 'templates': {version: [(id, Unity's name), ...]}} or None (no Unity CLI),
# create(target, version, template, progress, cancel) -> makes the project folder (and its parents),
# folder() (optional) -> the folder offered for new projects.
RUNNER = None
_LOCK = threading.Lock()
_CACHE = {'at': 0.0, 'value': None}
_FOLDER_FLAG = {}


def _stand_in():
    return RUNNER is not None or ai_router.FAKE is not None


def available():
    """Whether a project can be made here, from files alone (no process)."""
    if RUNNER is not None:
        return RUNNER.options() is not None
    return ai_router.FAKE is None and unity_exe() is not None


def _env():
    return {**os.environ, 'UNITY_NO_BANNER': '1', 'UNITY_NON_INTERACTIVE': '1', 'UNITY_NO_CLOUD': '1'}


def _answer(text):
    """The CLI's JSON answer as (data, message of its first error)."""
    try:
        reply = json.loads(text)
    except (TypeError, ValueError):
        return None, ''
    if not isinstance(reply, dict):
        return None, ''
    errors = reply.get('errors') or []
    message = str(errors[0].get('message') or '') if errors and isinstance(errors[0], dict) else ''
    return (reply.get('data') if reply.get('success') else None), message.strip()


def _ask(exe, *args):
    """One listing command; its data, or None when it failed or took too long."""
    try:
        done = subprocess.run([str(exe), *args, '--json'], env=_env(), stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=LIST_SECONDS, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _answer(done.stdout.decode('utf-8', 'replace'))[0]


def version_key(version):
    """Newest first when sorted in reverse: 6000.4.0f1 > 6000.4.0b2 > 6000.3.22f1 > 2022.3.10f1 (alpha, beta, final, patch)."""
    found = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)([a-z])(\d+)', str(version))
    if not found:
        return [0, 0, 0, 0, 0]
    major, minor, patch, stage, build = found.groups()
    return [int(major), int(minor), int(patch), 'abfp'.find(stage), int(build)]


def version_label(version):
    """'Unity 6.3' for 6000.3.22f1, 'Unity 2022.3' for 2022.3.10f1."""
    parts = str(version).split('.')
    if len(parts) < 2:
        return 'Unity'
    return f'Unity 6.{parts[1]}' if parts[0] == '6000' else f'Unity {parts[0]}.{parts[1]}'


def template_items(found):
    """[(id, Unity's name)] as the screen's choices: the known starters first, in TEMPLATES' order."""
    order = list(TEMPLATES)
    items = []
    for name, shown in found:
        label, note = TEMPLATES.get(name, (shown or name, ''))
        items.append({'id': name, 'label': label, 'note': note, 'unity': shown or name})
    items.sort(key=lambda item: order.index(item['id']) if item['id'] in order else len(order))
    return items


def _is_file(path):
    try:
        return Path(str(path)).is_file()
    except OSError:
        return False


def _read(exe):
    """The Editors on this PC and each one's installed templates, asked of the CLI."""
    listed = [item for item in (_ask(exe, 'editors', '-i') or {}).get('items') or [] if isinstance(item, dict)]
    # The Hub goes on listing an Editor whose drive is not connected: it cannot make a project, so it is not offered.
    listed = [item for item in listed if not item.get('location') or _is_file(item['location'])]
    versions = sorted({str(item.get('version')) for item in listed if VERSION.fullmatch(str(item.get('version') or ''))},
                      key=version_key, reverse=True)
    templates = {}

    def of(version):
        listed = _ask(exe, 'templates', '-i', '--editor-version', version, '--brief')
        templates[version] = [(str(item.get('name')), str(item.get('displayName') or ''))
                              for item in (listed or {}).get('items') or []
                              if isinstance(item, dict) and item.get('name') and item.get('status') == 'ready']
    threads = [threading.Thread(target=of, args=(version,), daemon=True) for version in versions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    # Where each Editor is, for what it carries inside itself (unity_project.recorder_version).
    places = {str(item.get('version')): str(item.get('location') or '') for item in listed}
    return {'versions': versions, 'templates': templates, 'editors': {version: places.get(version) or '' for version in versions}}


def _hub_folder(env=None):
    """Where the Unity Hub puts new projects, when it says."""
    env = os.environ if env is None else env
    if not env.get('APPDATA'):
        return None
    try:
        saved = json.loads((Path(env['APPDATA']) / 'UnityHub' / 'projectDir.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    path = saved.get('directoryPath') if isinstance(saved, dict) else None
    return path if isinstance(path, str) and path else None


def default_folder(studio):
    """The folder a new project goes in: the one used last time, else the Unity Hub's, else Documents/UnityProjects."""
    try:
        saved = json.loads((studio.root / 'unity-create.json').read_text(encoding='utf-8'))
        last = saved.get('folder') if isinstance(saved, dict) else None
    except (OSError, ValueError):
        last = None
    for path in (last, None if _stand_in() else _hub_folder()):
        if isinstance(path, str) and path and not path.startswith(NETWORK) and Path(path).is_dir():
            return str(Path(path))
    if RUNNER is not None and hasattr(RUNNER, 'folder'):
        return str(RUNNER.folder())
    return str(Path.home() / 'Documents' / 'UnityProjects')


def state(studio):
    """What the lobby needs before anything is pressed. Starts no process."""
    return {'available': available()}


def options(studio, fresh=False):
    """What the screen offers: the Editor versions and each one's starter projects. Runs the CLI's listing commands
    (under a second each), kept for a minute."""
    if RUNNER is not None:
        read = RUNNER.options()
    elif ai_router.FAKE is not None:
        read = None
    else:
        exe = unity_exe()
        with _LOCK:
            if exe and (fresh or not _CACHE['value'] or time.monotonic() - _CACHE['at'] > CACHE_SECONDS):
                _CACHE.update(at=time.monotonic(), value=_read(exe))
            read = _CACHE['value'] if exe else None
    if read is None:
        return {'available': False, 'versions': [], 'folder': '', 'message': NO_CLI}
    versions = [{'version': version, 'label': version_label(version), 'templates': template_items(read['templates'].get(version) or [])}
                for version in read['versions']]
    versions = [item for item in versions if item['templates']]
    return {'available': True, 'versions': versions, 'folder': default_folder(studio),
            'message': '' if versions else NO_EDITOR}


def clean_name(name):
    """A project name that can be a Windows folder and one word of a command line."""
    name = name.strip() if isinstance(name, str) else ''
    if not name:
        raise Invalid(NAME_EMPTY)
    if len(name) > NAME_LIMIT:
        raise Invalid(NAME_LONG)
    if BAD_CHARS.search(name):
        raise Invalid(NAME_CHARS)
    # '-name' would be read as an option of the command; a closing dot or blank is dropped by Windows.
    if name[0] in '-.' or name[-1] in '. ':
        raise Invalid(NAME_EDGE)
    if name.split('.')[0].upper() in RESERVED:
        raise Invalid(NAME_RESERVED)
    return name


def clean_folder(path):
    """The parent folder: a full path on this PC, never a network share. It may not exist yet."""
    path = path.strip() if isinstance(path, str) else ''
    if not path or path.startswith(NETWORK) or BAD_CHARS.search(path.replace('\\', '').replace('/', '').replace(':', '', 1)):
        raise Invalid(FOLDER_BAD)
    folder = Path(path)
    if not folder.is_absolute() or not folder.drive:
        raise Invalid(FOLDER_BAD)
    try:
        if folder.exists() and not folder.is_dir():
            raise Invalid(FOLDER_FILE)
    except OSError as error:
        raise Invalid(FOLDER_BAD) from error
    return folder


def folder_flag(exe, run=subprocess.run):
    """The option that names the parent folder: --output-dir, or --path on a CLI from before it was renamed (a newer one
    still takes --path, with a warning). Read from the command's own help, once."""
    key = str(exe)
    if key not in _FOLDER_FLAG:
        try:
            said = run([key, 'projects', 'create', '--help'], env=_env(), stdin=subprocess.DEVNULL, capture_output=True,
                       timeout=LIST_SECONDS, creationflags=NO_WINDOW).stdout
        except (OSError, subprocess.TimeoutExpired):
            return '--path'   # not kept: the next project asks again
        _FOLDER_FLAG[key] = '--output-dir' if b'--output-dir' in (said or b'') else '--path'
    return _FOLDER_FLAG[key]


def create_command(exe, name, version, template, folder, flag='--output-dir'):
    return [str(exe), 'projects', 'create', name, flag, str(folder), '--editor-version', version,
            '--template', template, '--no-cloud', '--json']


def ensure_pipeline(exe, target, run=subprocess.run):
    """Give a new project the Pipeline package when the CLI that made it did not. --no-skill: only the project is
    touched, never an AI client's own folders. A failure is not the project's: it is made either way, and the AI
    step says what is missing when it is reached."""
    if has_pipeline(target):
        return True
    try:
        run([str(exe), 'pipeline', 'install', '--project-path', str(target), '--no-skill', '--json'], env=_env(),
            stdin=subprocess.DEVNULL, capture_output=True, timeout=PIPELINE_SECONDS, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return has_pipeline(target)


def _run_cli(studio, name, version, template, folder, progress, cancel):
    exe = unity_exe()
    if not exe:
        raise Invalid(NO_CLI)
    logs = studio.root / 'unity-create'
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / 'last.log'
    doing = f'유니티가 «{name}» 프로젝트를 만드는 중… (1분쯤 걸려요)'
    with log_path.open('wb') as log:
        process = subprocess.Popen(create_command(exe, name, version, template, folder, folder_flag(exe)), cwd=str(folder), env=_env(),
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        started = time.monotonic()
        try:
            while process.poll() is None:
                waited = time.monotonic() - started
                if cancel is not None and cancel.is_set():
                    raise Invalid(STOPPED)
                if waited > CREATE_LIMIT:
                    raise Invalid('프로젝트 만들기가 너무 오래 걸려서 멈췄어요. 다시 눌러 주세요.')
                progress(min(.9, .1 + .8 * waited / USUAL_SECONDS), doing)
                time.sleep(.3)
        finally:
            _stop_tree(process)
    if process.returncode:
        try:
            said = _answer(log_path.read_text(encoding='utf-8', errors='replace'))[1]
        except OSError:
            said = ''
        raise Invalid(f'{FAILED} {said}'.strip())
    progress(.92, 'AI가 유니티를 다룰 수 있게 준비하는 중…')
    ensure_pipeline(exe, folder / name)
    # The rest of what the flow needs: Recorder, folders for code and tests, notes for the AI, a git repository.
    editor = ((_CACHE['value'] or {}).get('editors') or {}).get(version) or None
    unity_project.prepare(folder / name, name, editor=editor, made=f'유니티 {version}')


def _make(studio, name, version, template, folder, progress, cancel):
    target = folder / name
    progress(.05, '유니티 프로젝트를 준비하는 중…')
    if target.exists():
        raise Invalid(EXISTS)
    try:
        if RUNNER is not None:
            RUNNER.create(target, version, template, progress, cancel)
        else:
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise Invalid(FOLDER_BAD) from error
            _run_cli(studio, name, version, template, folder, progress, cancel)
        if not is_unity_project(str(target)):
            raise Invalid(FAILED)
    except BaseException:
        # Only what this run made: the folder did not exist a moment ago. A half-made one would block the same name.
        shutil.rmtree(target, ignore_errors=True)
        raise
    progress(.95, '새 게임을 시리즈로 연결하는 중…')
    atomic_json(studio.root / 'unity-create.json', {'folder': str(folder)})
    connected = studio.home.connect({'path': str(target)})
    return {'path': str(target), 'seriesId': connected['series']['activeId']}


def create(studio, data):
    """Start the job that makes the project and connects it. One at a time."""
    data = data if isinstance(data, dict) else {}
    name = clean_name(data.get('name'))
    folder = clean_folder(data.get('folder'))
    offered = options(studio)
    if not offered['available']:
        raise Invalid(offered['message'] or NO_CLI)
    version = next((item for item in offered['versions'] if item['version'] == data.get('version')), None)
    if not version or not any(item['id'] == data.get('template') for item in version['templates']):
        raise Invalid(PICK_AGAIN)
    if (folder / name).exists():
        raise Invalid(EXISTS)
    with _LOCK:
        if studio.jobs.active_for(None, RESOURCE):
            raise Invalid(BUSY)
        job = studio.jobs.submit(KIND, lambda progress, cancel: _make(studio, name, version['version'], data['template'],
                                                                      folder, progress, cancel), None, RESOURCE)
    return {'job': job}
