"""Claude Code (headless, the user's subscription) as the game-implementing agent.

AION hands it its own MCP config (unityMCP only), a short tool allowlist and no shell (dontAsk denies the rest):
it may read, edit and drive Unity, but cannot run git or other commands, or touch OBS. AION's git ignores hooks
and refuses to commit when the agent changed .git/config or .git/hooks (gamegit.py).

unityMCP is one of two servers, whichever the game can be driven by:
  Unity's own   `unity mcp`, built into the Unity CLI. It drives the Editor through the game's Pipeline package
                (com.unity.pipeline, which `unity projects create` adds to a new project). Nothing else to install.
  MCP for Unity the com.coplaydev.unity-mcp package of the game, started through uvx.
Unity's own comes first. An agent without a shell reaches the Editor only through this server, so the work order
(workorder.py) tells it how to use the server it was given.
"""
import json
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .ai import AIError
from .capture import demo_menu_ok
from .store import Invalid
from .subscriptions import CLAUDE_EXE, NO_WINDOW, _stop_tree, claude_login_refused, clean_env
from .unity_cli import has_pipeline, unity_exe

# No shell at all: even read-only git can write any file (`git log --output=...`). AION gives the agent the recent
# commits in the work order and does all git itself.
ALLOWED_TOOLS = ['Read', 'Edit', 'Write', 'Glob', 'Grep', 'mcp__unityMCP']
DISALLOWED_TOOLS = ['Bash']
# What Unity's own server shows the agent (read from a real `unity mcp` of CLI 1.3.0, Pipeline 1.0.1): one tool per
# command group, which is about 40 tools instead of 180. Left out are the groups a scene's work never needs (player
# builds, packages, the profiler, the Pipeline's own listing, hot reload of a built player) and the three commands
# that would end the session or wipe the user's console.
UNITY_HIDDEN_GROUPS = 'build,build.target,package,diagnostics,pipeline,script.methodreload'
UNITY_HIDDEN_TOOLS = 'editor.quit,runtime.quit,console.clear'
NO_MCP = ('이 게임에는 AI가 유니티를 다룰 도구가 없어요. 유니티 CLI가 있으면 게임 폴더에서 unity pipeline install을 한 번 실행해 주세요. '
          '(MCP for Unity 패키지를 쓰는 게임이면 유니티에서 한 번 열어 패키지를 받아 주세요.)')


def _coplay_versions(unity_root):
    versions = []
    for package in sorted(Path(unity_root).glob('Library/PackageCache/com.coplaydev.unity-mcp@*/package.json')):
        try:
            versions.append(json.loads(package.read_text(encoding='utf-8'))['version'])
        except (OSError, ValueError, KeyError):
            continue
    return versions


def unity_mcp_kind(unity_root, cli=None):
    """Which server this game gets: 'unity' (Unity's own), 'coplay' (MCP for Unity) or None. From files alone.
    cli is the Unity CLI; None looks for it, False says there is none."""
    cli = unity_exe() if cli is None else cli
    if cli and has_pipeline(unity_root):
        return 'unity'
    return 'coplay' if _coplay_versions(unity_root) else None


def unity_mcp_config(unity_root, uvx=None, cli=None):
    """The agent's MCP config for this game: Unity's own server when the game has the Pipeline package and the Unity
    CLI is on this PC, else the MCP for Unity server matching the package installed in the game."""
    cli = unity_exe() if cli is None else cli
    if cli and has_pipeline(unity_root):
        # Pinned to this game: the server finds the Editor that has it open, and no other project's Editor.
        return {'mcpServers': {'unityMCP': {'command': str(cli), 'args': [
            'mcp', '--project-path', str(unity_root), '--tool-groups', '--exclude-tool-groups', UNITY_HIDDEN_GROUPS,
            '--exclude-tools', UNITY_HIDDEN_TOOLS], 'env': {'UNITY_NO_BANNER': '1', 'UNITY_NON_INTERACTIVE': '1'}}}}
    versions = _coplay_versions(unity_root)
    if not versions:
        raise Invalid(NO_MCP)
    uvx = uvx or shutil.which('uvx')
    if not uvx:
        raise Invalid('uvx를 찾지 못했어요. MCP for Unity 설치 안내대로 uv를 설치해 주세요.')
    return {'mcpServers': {'unityMCP': {'command': str(uvx), 'args': [
        '--from', f'mcpforunityserver=={versions[-1]}', 'mcp-for-unity', '--transport', 'stdio']}}}


def mcp_kind(config):
    """Which server a config starts: 'unity', 'coplay', or None for anything else (a stand-in's)."""
    try:
        args = config['mcpServers']['unityMCP']['args']
    except (KeyError, TypeError):
        return None
    if not isinstance(args, list):
        return None
    return 'unity' if args[:1] == ['mcp'] else 'coplay' if 'mcp-for-unity' in args else None


def parse_summary(text):
    """The agent's last-line JSON contract; a missing or broken line keeps the text and leaves the rest unknown."""
    text = (text or '').strip()
    last = text.splitlines()[-1].strip() if text else ''
    try:
        value = json.loads(last) if last.startswith('{') else None
    except ValueError:
        value = None
    if not isinstance(value, dict):
        return {'summary': text[-500:], 'changed': None, 'demoMenu': None}
    menu = value.get('demoMenu')
    valid_menu = demo_menu_ok(menu)
    return {'summary': str(value.get('summary') or '')[:500],
            'changed': value['changed'] if isinstance(value.get('changed'), bool) else None,
            'demoMenu': menu if valid_menu else None}


def _tool_label(name, args):
    if name.startswith('mcp__unityMCP__'):
        # Unity's own server has one tool per command group: the command says what is being done ("scene save").
        command = (args or {}).get('command')
        named = isinstance(command, str) and 0 < len(command) <= 40
        return 'unity: ' + name[len('mcp__unityMCP__'):] + (f' {command}' if named else '')
    path = (args or {}).get('file_path') or (args or {}).get('path')
    return f'{name} {Path(path).name}' if isinstance(path, str) and path else name


def _events(message):
    kind = message.get('type')
    if kind == 'system' and message.get('subtype') == 'init':
        yield 'start', f'Claude 시작 ({message.get("model", "")})'
    elif kind == 'assistant':
        for part in (message.get('message') or {}).get('content') or []:
            if part.get('type') == 'text' and part.get('text', '').strip():
                yield 'say', part['text'].strip()[:140]
            elif part.get('type') == 'tool_use':
                yield 'tool', _tool_label(part.get('name', ''), part.get('input'))


def run_claude(prompt, cwd, *, mcp_config_path, command=None, timeout=2400, cancel=None, on_event=None, max_turns=120,
               model=None, effort=None):
    """Run one headless Claude Code task in the game folder; returns the parsed result or raises AIError.

    model and effort are the AI choice's game part; None leaves Claude Code's own default."""
    # The user's global hooks (memory, auto-commit, notifications) would act inside AION's checkpoints.
    settings = Path(mcp_config_path).with_name('agent-settings.json')
    settings.write_text(json.dumps({'disableAllHooks': True}), encoding='utf-8')
    args = [*(command or [str(CLAUDE_EXE)]), '-p', '--output-format', 'stream-json', '--verbose',
            '--strict-mcp-config', '--mcp-config', str(mcp_config_path), '--settings', str(settings),
            '--allowedTools', ','.join(ALLOWED_TOOLS), '--disallowedTools', ','.join(DISALLOWED_TOOLS),
            # dontAsk: anything not listed is denied, whatever defaultMode the user's own settings choose.
            '--permission-mode', 'dontAsk', '--max-turns', str(max_turns),
            *(['--model', model] if model else []), *(['--effort', effort] if effort else [])]
    try:
        process = subprocess.Popen(args, cwd=str(cwd), env=clean_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace',
                                   creationflags=NO_WINDOW)
    except OSError as exc:
        raise AIError('Claude Code를 실행하지 못했어요. 설치와 로그인을 확인해 주세요.') from exc
    lines, errors = queue.Queue(), []
    threading.Thread(target=lambda: [lines.put(line) for line in process.stdout] + [lines.put(None)], daemon=True).start()
    threading.Thread(target=lambda: errors.extend(process.stderr), daemon=True).start()
    model, result = '', None
    deadline = time.monotonic() + timeout
    try:
        process.stdin.write(prompt)
        process.stdin.close()
        while True:
            if cancel is not None and cancel.is_set():
                raise AIError('게임 구현을 취소했어요.')
            if time.monotonic() > deadline:
                raise AIError('Claude가 정해진 시간 안에 끝내지 못했어요. 장면을 더 작게 나눠 주세요.')
            try:
                line = lines.get(timeout=.2)
            except queue.Empty:
                continue
            if line is None:
                break
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get('type') == 'system' and message.get('subtype') == 'init':
                model = message.get('model', '')
            if message.get('type') == 'result':
                result = message
            for kind, text in _events(message):
                if on_event:
                    on_event(time.time(), kind, text)
        process.wait(timeout=30)
    finally:
        _stop_tree(process)
    if result is None:
        tail = ''.join(errors).strip()[-300:]
        raise AIError('Claude가 결과 없이 끝났어요. ' + (tail or f'종료 코드 {process.returncode}'))
    if result.get('is_error') or result.get('subtype') != 'success':
        said = str(result.get('result') or result.get('subtype'))[:300]
        if claude_login_refused(said):  # Claude Code's own sentence is English; a beginner reads this one
            raise AIError('Claude Code 로그인이 안 돼 있거나 로그인 기간이 끝났어요. 다시 로그인한 뒤 눌러 주세요.')
        raise AIError('Claude 작업이 실패했어요: ' + said)
    return {'ok': True, **parse_summary(result.get('result')), 'model': model, 'turns': result.get('num_turns')}
