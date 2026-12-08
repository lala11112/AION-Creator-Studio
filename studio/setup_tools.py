"""One press sets up a program this app needs: the maker's own installer, then (for an AI) its sign-in window.

Nothing here starts on its own: only a press on [딸깍 설치] / [로그인 창 열기] / [한 번에 준비하기]. A request names a
tool by its id and nothing more; every command is fixed in this file. The installers are the makers' own, as their
pages give them (read 2026-12-08):
  Claude Code  irm https://claude.ai/install.ps1 | iex               -> ~/.local/bin/claude.exe
  Codex        irm https://chatgpt.com/codex/install.ps1 | iex       -> %LOCALAPPDATA%/Programs/OpenAI/Codex/bin/codex.exe
  Gemini       irm https://antigravity.google/cli/install.ps1 | iex  -> %LOCALAPPDATA%/agy/bin/agy.exe
  the others   winget install --id <id> -e   (FFmpeg, Git, uv, OBS Studio)
An installer changes the PATH of programs started later, never of this one, so after each install the PATH is read
again from Windows. Whether an install worked is judged by finding the program, not by the installer's exit code.
"""
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import ai_router, toolopen
from .agent import unity_mcp_kind
from .ai import AIError
from .capture import unity_root
from .series_store import game_kind
from .store import Invalid
from .subscriptions import NO_WINDOW, _stop_tree, clean_env

AIS = ai_router.AIS
TOOLS = (*AIS, 'ffmpeg', 'git', 'uv', 'obs')
KIND = 'setup-install'
# One installer at a time (two winget runs fight over the same lock): every install job shares this resource.
RESOURCE = 'setup'
NEW_CONSOLE = getattr(subprocess, 'CREATE_NEW_CONSOLE', 0)
INSTALL_LIMIT = 1800   # seconds; the largest download here (OBS) is about 150 MB
ASKS = ' Windows가 허용할지 물으면 [예]를 눌러 주세요.'
SPEC = {
    'claude': {'label': 'Claude Code', 'maker': 'Anthropic', 'why': '주제와 대본을 쓰고 게임을 만드는 AI예요.',
               'missing': 'Claude Code가 이 PC에 없어요.', 'script': 'https://claude.ai/install.ps1', 'seconds': 90,
               'page': 'https://code.claude.com/docs/en/setup'},
    'codex': {'label': 'Codex', 'maker': 'OpenAI', 'why': 'ChatGPT 구독으로 쓰는 AI예요.',
              'missing': 'Codex가 이 PC에 없어요.', 'script': 'https://chatgpt.com/codex/install.ps1', 'seconds': 90,
              'page': 'https://github.com/openai/codex'},
    'gemini': {'label': 'Gemini', 'maker': 'Google', 'why': 'Google 구독으로 쓰는 AI예요. (Antigravity CLI)',
               'missing': 'Antigravity CLI(agy)가 이 PC에 없어요.', 'script': 'https://antigravity.google/cli/install.ps1',
               'seconds': 90, 'page': 'https://antigravity.google/docs/getting-started'},
    'ffmpeg': {'label': '영상 도구', 'maker': 'FFmpeg', 'why': '찍은 화면을 자르고 이어 붙여 영상으로 만들어요.',
               'missing': '영상 도구(FFmpeg)가 이 PC에 없어요.', 'winget': 'Gyan.FFmpeg', 'seconds': 120,
               'page': 'https://www.gyan.dev/ffmpeg/builds/'},
    'git': {'label': 'Git', 'maker': 'Git for Windows', 'why': 'AI가 고친 게임을 언제든 되돌릴 수 있게 해요.',
            'missing': 'Git이 이 PC에 없어요.', 'winget': 'Git.Git', 'seconds': 150, 'asks': True,
            'page': 'https://gitforwindows.org/'},
    'uv': {'label': 'uv', 'maker': 'Astral', 'why': 'AI가 유니티를 직접 다룰 수 있게 이어 줘요.',
           'missing': 'uv가 이 PC에 없어요.', 'winget': 'astral-sh.uv', 'seconds': 60,
           'page': 'https://docs.astral.sh/uv/getting-started/installation/'},
    'obs': {'label': 'OBS Studio', 'maker': 'OBS Project', 'why': '게임을 만드는 과정을 화면으로 녹화해요.',
            'missing': 'OBS Studio가 이 PC에 없어요.', 'winget': 'OBSProject.OBSStudio', 'seconds': 240, 'asks': True,
            'page': 'https://obsproject.com/'},
}
# What each AI's own program is told to do for a sign-in. Antigravity has no sign-in command: running it asks.
LOGIN = {'claude': ('auth', 'login'), 'codex': ('login',), 'gemini': ()}
CLOSE_LINE = '로그인을 마쳤으면 Enter를 눌러 이 창을 닫아 주세요'
UNKNOWN = '준비할 프로그램을 다시 골라 주세요.'
BUSY = '다른 프로그램을 설치하는 중이에요. 끝난 뒤에 눌러 주세요.'
PRACTICE = '연습 화면에서는 프로그램을 설치하지 않아요.'
NO_WINGET = '이 PC에는 Windows 설치 도구(winget)가 없어요. 아래 [직접 설치하기]로 설치해 주세요.'
STOPPED = '설치를 멈췄어요.'

# Tests and the practice server: when set, no installer and no window is started and only this is called:
# present(tool) -> True / False / None (None = look at the PC), install(tool, progress, cancel), login(tool).
RUNNER = None
_LOCK = threading.Lock()
_RUNNING = {}   # install job id -> tool
_LOGINS = {}    # tool -> the sign-in window's process, so a second press does not open a second window


def _spec(tool):
    if not isinstance(tool, str) or tool not in SPEC:
        raise Invalid(UNKNOWN)
    return SPEC[tool]


def _stand_in():
    """True when nothing real may start: a test or the practice server replaced the AIs or the installers."""
    return RUNNER is not None or ai_router.FAKE is not None


# The PATH as Windows has it now

def _windows_paths():
    """The folders a program started now would get: the machine's PATH, then the user's."""
    try:
        import winreg
    except ImportError:
        return []
    found = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\Session Manager\Environment'),
                      (winreg.HKEY_CURRENT_USER, 'Environment')):
        try:
            with winreg.OpenKey(hive, key) as opened:
                value = winreg.QueryValueEx(opened, 'Path')[0]
        except OSError:
            continue
        found += [os.path.expandvars(part.strip()) for part in str(value).split(os.pathsep) if part.strip()]
    return found


def merged_path(current, fresh):
    """`current` with the folders of `fresh` it lacks added at its end (compared without case or a closing slash)."""
    parts = [part for part in str(current or '').split(os.pathsep) if part]
    seen = {os.path.normcase(part.rstrip('\\/')) for part in parts}
    for part in fresh:
        key = os.path.normcase(str(part).rstrip('\\/'))
        if key and key not in seen:
            seen.add(key)
            parts.append(str(part))
    return os.pathsep.join(parts)


def refresh_path(read=_windows_paths):
    os.environ['PATH'] = merged_path(os.environ.get('PATH', ''), read())


# Is it on this PC

def find_ffmpeg(env=None, which=shutil.which):
    """ffmpeg.exe installed after this process started: on the PATH, then where winget keeps it. None when absent."""
    env = os.environ if env is None else env
    found = which('ffmpeg')
    if found:
        return Path(found)
    if not env.get('LOCALAPPDATA'):
        return None
    winget = Path(env['LOCALAPPDATA']) / 'Microsoft' / 'WinGet'
    try:
        packed = sorted(winget.glob('Packages/Gyan.FFmpeg*/*/bin/ffmpeg.exe'), reverse=True)
    except OSError:
        packed = []
    return next((place for place in [winget / 'Links' / 'ffmpeg.exe', *packed] if place.is_file()), None)


def adopt_ffmpeg(studio):
    """The media engine chose its ffmpeg when the app started: one installed since then is taken up here."""
    if _stand_in():
        return
    media = studio.media
    if Path(str(getattr(media, 'ffmpeg', '') or '')).is_file():
        return
    found = find_ffmpeg()
    if not found:
        return
    media.ffmpeg = str(found)
    probe = found.with_name('ffprobe.exe')
    if probe.is_file():
        media.ffprobe = str(probe)
    media._encoder = None


def _present(studio, tool):
    """Whether the program is on this PC, from files alone (no process). None = only its own check can tell."""
    if RUNNER is not None:
        answer = RUNNER.present(tool)
        if answer is not None:
            return bool(answer)
    if tool in AIS:
        # Codex may live inside its desktop app, which only Windows can say; a stand-in AI has no program at all.
        if tool == 'codex' or ai_router.FAKE is not None:
            return None
        return bool(ai_router.claude_exe() if tool == 'claude' else ai_router.agy_exe())
    if tool == 'ffmpeg':
        return Path(str(getattr(studio.media, 'ffmpeg', '') or '')).is_file() or bool(find_ffmpeg())
    if tool == 'git':
        return bool(shutil.which('git'))
    if tool == 'uv':
        return bool(shutil.which('uvx'))
    return bool(toolopen.obs_exe())


def _status(studio, tool):
    """(status, message): ready, install, login, or unchecked (an AI whose login was never looked at)."""
    spec = SPEC[tool]
    present = _present(studio, tool)
    if tool not in AIS:
        return ('ready', '') if present else ('install', spec['missing'])
    record = studio.ai_connections.get(tool) or {}
    status, message = record.get('status'), record.get('message') or ''
    if record.get('apiMode') and status == 'ready':
        return 'ready', message
    if present is False:
        return 'install', spec['missing']
    if status == 'install' and present:
        return 'unchecked', ''   # installed since the last check
    if status == 'error':
        return 'login', message
    if status == 'install':
        return 'install', spec['missing']
    if status in ('ready', 'login'):
        return status, message
    return 'unchecked', ''


def wanted_ais(studio):
    """The AIs the settings use; with none chosen yet, Claude Code (the one press connects it and makes it the main)."""
    block = ai_router.effective(studio)
    used = {ai_router.resolve(block, part)['ai'] for part in ai_router.PARTS} - {''}
    return used or {'claude'}


def state(studio):
    """What the setup screen shows. Starts no process."""
    wanted = wanted_ais(studio)
    active = studio.series.active()
    unity = game_kind(active) == 'unity'
    # uv only starts MCP for Unity. A game driven by Unity's own MCP server (agent.py) has no use for it.
    own_mcp = unity and unity_mcp_kind(unity_root(active.get('gameProjectPath') or '')) == 'unity'
    running = studio.jobs.active_for(None, RESOURCE)
    running_tool = _RUNNING.get(running['id']) if running and running.get('kind') == KIND else None
    items = []
    for tool in TOOLS:
        spec = SPEC[tool]
        status, message = _status(studio, tool)
        items.append({'id': tool, 'label': spec['label'], 'maker': spec['maker'], 'why': spec['why'], 'page': spec['page'],
                      'ai': tool in AIS, 'status': status, 'message': message,
                      # A video needs FFmpeg always; Git, uv and OBS only for a connected Unity game.
                      'needed': tool in wanted if tool in AIS else tool == 'ffmpeg' or (unity and not (tool == 'uv' and own_mcp)),
                      'jobId': running['id'] if running_tool == tool else None})
    return {'items': items, 'unset': not ai_router.effective(studio)['main'],
            'missing': [item['id'] for item in items if item['needed'] and item['status'] in ('install', 'login')]}


# Choosing the AI for a user who has not

def adopt_main(studio, prefer=None):
    """With no AI chosen yet, a connected one becomes the main AI: the one just set up, else Claude Code first (only
    it fixes a Unity game). Returns its id, or None when nothing changed."""
    with studio.settings_lock:
        block = ai_router.effective(studio)
        if studio.ai_legacy or block['main']:
            return None
        ready = [ai for ai in AIS if (studio.ai_connections.get(ai) or {}).get('status') == 'ready']
        chosen = prefer if prefer in ready else (ready[0] if ready else None)
        if chosen:
            studio.set_settings({'ai': {**block, 'main': chosen}})
        return chosen


def check(studio, tool=None, scope=None):
    """Look again and answer with the state. This starts the AIs' own login checks (no AI is called): of one tool,
    of every AI, or with scope 'used' only of the AIs the settings use (the quiet look when the app starts)."""
    if tool is not None:
        _spec(tool)
    if not _stand_in():
        refresh_path()
    adopt_ffmpeg(studio)
    if tool is not None:
        ais = [tool] if tool in AIS else []
    else:
        ais = [ai for ai in AIS if ai in wanted_ais(studio)] if scope == 'used' else list(AIS)
    for ai in ais:
        # A program that is plainly absent needs no process to say so.
        if _present(studio, ai) is not False:
            ai_router.check(studio, ai)
    adopted = adopt_main(studio, prefer=tool)
    return {**state(studio), 'adopted': adopted}


# Installing

def install_command(tool, which=shutil.which):
    spec = _spec(tool)
    if spec.get('script'):
        # The maker's own line. -NonInteractive: a question nobody can see fails at once instead of waiting forever.
        return ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-Command',
                f"irm {spec['script']} | iex"]
    winget = which('winget')
    if not winget:
        raise Invalid(NO_WINGET)
    return [winget, 'install', '--id', spec['winget'], '-e', '--source', 'winget', '--silent',
            '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity']


def _run_installer(studio, tool, progress, cancel):
    """Run the installer hidden, its output into <data>/setup/<tool>.log. Returns its exit code."""
    spec = SPEC[tool]
    args = install_command(tool)
    folder = studio.root / 'setup'
    folder.mkdir(parents=True, exist_ok=True)
    doing = f"{spec['label']} 설치 중…" + (ASKS if spec.get('asks') else '')
    # Codex's installer asks before replacing an older install unless told not to ask.
    env = {**os.environ, 'CODEX_NON_INTERACTIVE': '1'}
    with (folder / f'{tool}.log').open('wb') as log:
        process = subprocess.Popen(args, cwd=str(folder), env=env, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        started = time.monotonic()
        try:
            while process.poll() is None:
                waited = time.monotonic() - started
                if cancel is not None and cancel.is_set():
                    raise Invalid(STOPPED)
                if waited > INSTALL_LIMIT:
                    raise Invalid(f"{spec['label']} 설치가 너무 오래 걸려서 멈췄어요. 인터넷 연결을 확인하고 다시 눌러 주세요.")
                # No installer says how far it is: the bar follows the usual time and waits near the end.
                progress(min(.9, .1 + .8 * waited / spec['seconds']), doing)
                time.sleep(.3)
        finally:
            _stop_tree(process)
    return process.returncode


def _install(studio, tool, progress, cancel):
    spec = SPEC[tool]
    progress(.05, f"{spec['label']} 설치를 준비하는 중…")
    code = 0
    if RUNNER is not None:
        RUNNER.install(tool, progress, cancel)
    elif ai_router.FAKE is not None:
        raise Invalid(PRACTICE)
    else:
        code = _run_installer(studio, tool, progress, cancel)
        refresh_path()
    progress(.95, '설치됐는지 확인하는 중…')
    failed = f"{spec['label']} 설치에 실패했어요. 인터넷 연결을 확인하고 다시 눌러 주세요."
    if tool in AIS:
        ai_router.check(studio, tool)
        status = (studio.ai_connections.get(tool) or {}).get('status')
        if status == 'install':
            raise Invalid(failed)
        adopt_main(studio, prefer=tool)
        return {'tool': tool, 'status': 'ready' if status == 'ready' else 'login'}
    adopt_ffmpeg(studio)
    if not _present(studio, tool):
        raise Invalid(failed if code else f"{spec['label']} 설치는 끝났는데 아직 찾지 못했어요. 앱을 껐다 켠 뒤 다시 확인해 주세요.")
    return {'tool': tool, 'status': 'ready'}


def install(studio, tool):
    """Start the install job of one tool. One at a time."""
    _spec(tool)
    with _LOCK:
        if studio.jobs.active_for(None, RESOURCE):
            raise Invalid(BUSY)
        job = studio.jobs.submit(KIND, lambda progress, cancel: _install(studio, tool, progress, cancel), None, RESOURCE)
        _RUNNING[job['id']] = tool
    return {'job': job, 'tool': tool}


# Signing in

def _ai_exe(studio, tool):
    if tool == 'claude':
        return ai_router.claude_exe()
    if tool == 'gemini':
        return ai_router.agy_exe()
    try:
        return studio.ai._command()[0]
    except (AIError, OSError, IndexError):
        return None


def login_command(tool, exe):
    """A console that runs the program's own sign-in and then waits for Enter, so a refusal can be read."""
    quoted = "'" + str(exe).replace("'", "''") + "'"
    line = ' '.join(['&', quoted, *LOGIN[tool]])
    return ['powershell.exe', '-NoProfile', '-Command', f"{line}; Read-Host '{CLOSE_LINE}'"]


def login(studio, tool):
    """Open the AI's own sign-in in a window of its own. Answers at once; the screen then asks check() until it is in."""
    spec = _spec(tool)
    if tool not in AIS:
        raise Invalid(UNKNOWN)
    if RUNNER is not None:
        RUNNER.login(tool)
        return {'tool': tool, 'opened': True}
    if ai_router.FAKE is not None:
        raise Invalid(PRACTICE)
    if tool == 'codex' and getattr(studio.ai, 'provider', 'codex') == 'api':
        raise Invalid('Codex를 API 키로 쓰고 있어서 로그인이 필요 없어요.')
    exe = _ai_exe(studio, tool)
    if not exe:
        raise Invalid(f"{spec['missing']} 먼저 설치해 주세요.")
    folder = studio.root / 'ai-choice'
    folder.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        window = _LOGINS.get(tool)
        if window is not None and window.poll() is None:
            return {'tool': tool, 'opened': False}
        # The subscription login only (as every job runs): no paid-provider key from the environment.
        _LOGINS[tool] = subprocess.Popen(login_command(tool, exe), cwd=str(folder), env=clean_env(),
                                         creationflags=NEW_CONSOLE)
    return {'tool': tool, 'opened': True}
