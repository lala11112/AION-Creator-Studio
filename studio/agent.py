"""Claude Code (headless, the user's subscription) as the game-implementing agent.

AION hands it its own MCP config (unityMCP only), a short tool allowlist and no shell (dontAsk denies the rest):
it may read, edit and drive Unity, but cannot run git or other commands, or touch OBS. AION's git ignores hooks
and refuses to commit when the agent changed .git/config or .git/hooks (gamegit.py).
"""
import json
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .ai import AIError
from .store import Invalid
from .subscriptions import CLAUDE_EXE, NO_WINDOW, _stop_tree, claude_login_refused, clean_env

# No shell at all: even read-only git can write any file (`git log --output=...`). AION gives the agent the recent
# commits in the work order and does all git itself.
ALLOWED_TOOLS = ['Read', 'Edit', 'Write', 'Glob', 'Grep', 'mcp__unityMCP']
DISALLOWED_TOOLS = ['Bash']
MENU_PREFIX = '하이작/'


def unity_mcp_config(unity_root, uvx=None):
    """MCP config for the MCP for Unity server matching the package installed in this Unity project."""
    versions = []
    for package in sorted(Path(unity_root).glob('Library/PackageCache/com.coplaydev.unity-mcp@*/package.json')):
        try:
            versions.append(json.loads(package.read_text(encoding='utf-8'))['version'])
        except (OSError, ValueError, KeyError):
            continue
    if not versions:
        raise Invalid('게임 유니티 프로젝트에 MCP for Unity 패키지가 없어요. 유니티에서 한 번 열어 패키지를 받아 주세요.')
    uvx = uvx or shutil.which('uvx')
    if not uvx:
        raise Invalid('uvx를 찾지 못했어요. MCP for Unity 설치 안내대로 uv를 설치해 주세요.')
    return {'mcpServers': {'unityMCP': {'command': str(uvx), 'args': [
        '--from', f'mcpforunityserver=={versions[-1]}', 'mcp-for-unity', '--transport', 'stdio']}}}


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
    valid_menu = isinstance(menu, str) and menu.startswith(MENU_PREFIX) and len(menu) <= 120 and '\n' not in menu
    return {'summary': str(value.get('summary') or '')[:500],
            'changed': value['changed'] if isinstance(value.get('changed'), bool) else None,
            'demoMenu': menu if valid_menu else None}


def _tool_label(name, args):
    if name.startswith('mcp__unityMCP__'):
        return 'unity: ' + name[len('mcp__unityMCP__'):]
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
