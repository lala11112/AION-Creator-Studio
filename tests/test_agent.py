import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio.agent import (ALLOWED_TOOLS, NO_MCP, UNITY_HIDDEN_GROUPS, UNITY_HIDDEN_TOOLS, _tool_label, mcp_kind, parse_summary,
                          run_claude, unity_mcp_config, unity_mcp_kind)
from studio.ai import AIError
from studio.store import Invalid

# Stands in for claude.exe: reads the prompt on stdin, records argv, prints stream-json like the real CLI.
FAKE = r'''
import json, sys, time
from pathlib import Path
prompt = sys.stdin.buffer.read().decode('utf-8')  # the real CLI reads and writes UTF-8 whatever the console code page
Path(sys.argv[1]).write_text(json.dumps({'argv': sys.argv[2:], 'prompt': prompt}, ensure_ascii=False), encoding='utf-8')
def out(value):
    sys.stdout.buffer.write((json.dumps(value, ensure_ascii=False) + '\n').encode('utf-8'))
    sys.stdout.buffer.flush()
out({'type': 'system', 'subtype': 'init', 'model': 'claude-opus-5-5', 'tools': ['Read', 'mcp__unityMCP__manage_scene']})
if 'MODE=hang' in prompt:
    time.sleep(30)
if 'MODE=crash' in prompt:
    print('boom', file=sys.stderr); sys.exit(1)
out({'type': 'assistant', 'message': {'content': [
    {'type': 'text', 'text': '기둥을 배치할게요.'},
    {'type': 'tool_use', 'name': 'mcp__unityMCP__manage_scene', 'input': {'action': 'get_active'}},
    {'type': 'tool_use', 'name': 'Edit', 'input': {'file_path': 'C:/game/Game/Assets/FirstDuel/Runtime/DuelArena.cs'}}]}})
if 'MODE=login' in prompt:
    out({'type': 'result', 'subtype': 'success', 'is_error': True, 'num_turns': 1, 'result':
         'Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login`'})
elif 'MODE=error' in prompt:
    out({'type': 'result', 'subtype': 'success', 'is_error': True, 'result': 'Claude AI usage limit reached', 'num_turns': 2})
else:
    final = '다 했어요.\n{"summary": "기둥 두 개를 세웠어요", "changed": true, "demoMenu": "하이작/첫 결투/자동 시연/기둥"}'
    out({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': final, 'num_turns': 7})
'''


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'fake_claude.py').write_text(FAKE, encoding='utf-8')
        self.record = self.root / 'record.json'
        self.command = [sys.executable, str(self.root / 'fake_claude.py'), str(self.record)]
        self.mcp = self.root / 'mcp.json'
        self.mcp.write_text('{}', encoding='utf-8')
        self.events = []

    def run_fake(self, prompt, **kwargs):
        return run_claude(prompt, self.root, mcp_config_path=self.mcp, command=self.command,
                          on_event=lambda *event: self.events.append(event), **kwargs)

    def test_success_parses_result_and_streams_events(self):
        result = self.run_fake('장면을 구현해 주세요')
        self.assertTrue(result['ok'])
        self.assertEqual(result['summary'], '기둥 두 개를 세웠어요')
        self.assertTrue(result['changed'])
        self.assertEqual(result['demoMenu'], '하이작/첫 결투/자동 시연/기둥')
        self.assertEqual((result['model'], result['turns']), ('claude-opus-5-5', 7))
        texts = [text for _, _, text in self.events]
        self.assertIn('기둥을 배치할게요.', texts)
        self.assertIn('unity: manage_scene', texts)
        self.assertIn('Edit DuelArena.cs', texts)
        sent = json.loads(self.record.read_text(encoding='utf-8'))
        self.assertEqual(sent['prompt'], '장면을 구현해 주세요')
        argv = sent['argv']
        self.assertIn('--strict-mcp-config', argv)
        self.assertEqual(argv[argv.index('--mcp-config') + 1], str(self.mcp))
        allowed = argv[argv.index('--allowedTools') + 1]
        self.assertEqual(allowed, ','.join(ALLOWED_TOOLS))
        self.assertNotIn('Bash', allowed)  # not even read-only git: `git log --output=<path>` writes any file
        self.assertEqual(argv[argv.index('--disallowedTools') + 1], 'Bash')
        # The user's own defaultMode (auto, bypass...) must not widen what the agent may do.
        self.assertEqual(argv[argv.index('--permission-mode') + 1], 'dontAsk')
        # The user's global hooks (memory, auto-commit, ...) must not run inside AION's agent (review finding).
        settings = Path(argv[argv.index('--settings') + 1])
        self.assertEqual(json.loads(settings.read_text(encoding='utf-8')), {'disableAllHooks': True})

    def test_error_result_raises_its_text(self):
        with self.assertRaises(AIError) as caught:
            self.run_fake('MODE=error')
        self.assertIn('usage limit', str(caught.exception))

    def test_an_ended_login_is_said_in_korean(self):
        with self.assertRaises(AIError) as caught:
            self.run_fake('MODE=login')
        self.assertEqual(str(caught.exception), 'Claude Code 로그인이 안 돼 있거나 로그인 기간이 끝났어요. 다시 로그인한 뒤 눌러 주세요.')

    def test_crash_without_result_raises(self):
        with self.assertRaises(AIError):
            self.run_fake('MODE=crash')

    def test_timeout_stops_the_process(self):
        started = time.monotonic()
        with self.assertRaises(AIError) as caught:
            self.run_fake('MODE=hang', timeout=1.5)
        self.assertIn('시간', str(caught.exception))
        self.assertLess(time.monotonic() - started, 15)

    def test_cancel_stops_the_process(self):
        cancel = threading.Event()
        threading.Timer(.8, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(AIError) as caught:
            self.run_fake('MODE=hang', cancel=cancel)
        self.assertIn('취소', str(caught.exception))
        self.assertLess(time.monotonic() - started, 15)

    def test_parse_summary(self):
        self.assertEqual(parse_summary('끝\n{"summary": "바꿨어요", "changed": false, "demoMenu": null}'),
                         {'summary': '바꿨어요', 'changed': False, 'demoMenu': None})
        loose = parse_summary('요약 JSON을 잊었어요')
        self.assertEqual((loose['changed'], loose['demoMenu']), (None, None))
        self.assertIn('잊었어요', loose['summary'])
        bad_menu = parse_summary('{"summary": "x", "changed": true, "demoMenu": "File/Quit"}')
        self.assertIsNone(bad_menu['demoMenu'])
        # A project the app made keeps its demos under 딸깍/ (unity_project.py).
        own = parse_summary('{"summary": "x", "changed": true, "demoMenu": "딸깍/점프 시연"}')
        self.assertEqual(own['demoMenu'], '딸깍/점프 시연')

    def test_unity_mcp_config_uses_installed_package_version(self):
        package = self.root / 'Library' / 'PackageCache' / 'com.coplaydev.unity-mcp@abc'
        package.mkdir(parents=True)
        (package / 'package.json').write_text('{"name": "com.coplaydev.unity-mcp", "version": "10.1.2"}', encoding='utf-8')
        config = unity_mcp_config(self.root, uvx='C:/tools/uvx.exe', cli=False)
        server = config['mcpServers']['unityMCP']
        self.assertEqual(server['command'], 'C:/tools/uvx.exe')
        self.assertIn('mcpforunityserver==10.1.2', server['args'])
        self.assertEqual((mcp_kind(config), unity_mcp_kind(self.root, cli=False)), ('coplay', 'coplay'))
        # A Unity CLI on this PC changes nothing for a game without Unity's own package.
        self.assertEqual(unity_mcp_config(self.root, uvx='C:/tools/uvx.exe', cli='C:/u/unity.exe'), config)
        with self.assertRaises(Invalid):
            unity_mcp_config(self.root / 'missing', uvx='C:/tools/uvx.exe', cli=False)

    def pipeline_game(self, text='{"dependencies": {"com.unity.pipeline": "1.0.1", "com.unity.ugui": "2.0.0"}}'):
        (self.root / 'Packages').mkdir(exist_ok=True)
        (self.root / 'Packages' / 'manifest.json').write_text(text, encoding='utf-8')

    def test_a_game_with_unitys_pipeline_package_gets_unitys_own_server(self):
        self.pipeline_game()
        config = unity_mcp_config(self.root, uvx='C:/tools/uvx.exe', cli='C:/u/unity.exe')
        server = config['mcpServers']['unityMCP']
        self.assertEqual(server['command'], 'C:/u/unity.exe')
        self.assertEqual(server['args'][:4], ['mcp', '--project-path', str(self.root), '--tool-groups'])
        self.assertEqual((mcp_kind(config), unity_mcp_kind(self.root, cli='C:/u/unity.exe')), ('unity', 'unity'))
        # What the agent is not given: making builds, changing packages, quitting the Editor, wiping the console.
        args = server['args']
        hidden = args[args.index('--exclude-tool-groups') + 1].split(',')
        self.assertEqual(args[args.index('--exclude-tool-groups') + 1], UNITY_HIDDEN_GROUPS)
        self.assertEqual(args[args.index('--exclude-tools') + 1], UNITY_HIDDEN_TOOLS)
        self.assertTrue({'build', 'build.target', 'package'} <= set(hidden))
        self.assertEqual(set(UNITY_HIDDEN_TOOLS.split(',')), {'editor.quit', 'runtime.quit', 'console.clear'})
        self.assertTrue(all(group not in hidden for group in ('scene', 'script', 'test', 'console', 'editor', 'editor.playmode', 'capture')))
        self.assertEqual(server['env']['UNITY_NON_INTERACTIVE'], '1')

    def test_without_the_unity_cli_the_game_keeps_mcp_for_unity(self):
        self.pipeline_game()
        package = self.root / 'Library' / 'PackageCache' / 'com.coplaydev.unity-mcp@abc'
        package.mkdir(parents=True)
        (package / 'package.json').write_text('{"name": "com.coplaydev.unity-mcp", "version": "10.1.2"}', encoding='utf-8')
        config = unity_mcp_config(self.root, uvx='C:/tools/uvx.exe', cli=False)
        self.assertEqual((config['mcpServers']['unityMCP']['command'], mcp_kind(config)), ('C:/tools/uvx.exe', 'coplay'))
        self.assertEqual(unity_mcp_kind(self.root, cli=False), 'coplay')

    def test_a_game_with_no_way_in_says_what_to_do(self):
        self.pipeline_game()
        with self.assertRaises(Invalid) as raised:
            unity_mcp_config(self.root, uvx='C:/tools/uvx.exe', cli=False)
        self.assertEqual(str(raised.exception), NO_MCP)
        self.assertIn('unity pipeline install', NO_MCP)
        self.assertIsNone(unity_mcp_kind(self.root, cli=False))
        # A manifest that cannot be read is a game without the package, not an error of its own.
        for text in ('not json', '[]', '{"dependencies": []}', '{"dependencies": {"com.unity.ugui": "2.0.0"}}'):
            self.pipeline_game(text)
            self.assertIsNone(unity_mcp_kind(self.root, cli='C:/u/unity.exe'), text)

    def test_any_other_config_is_neither_server(self):
        for config in (None, {}, {'mcpServers': {}}, {'mcpServers': {'unityMCP': {}}}, {'mcpServers': {'unityMCP': {'args': 'mcp'}}},
                       {'mcpServers': {'unityMCP': {'command': 'x', 'args': ['serve']}}}):
            self.assertIsNone(mcp_kind(config), config)

    def test_the_progress_line_names_the_unity_command(self):
        self.assertEqual(_tool_label('mcp__unityMCP__scene', {'command': 'save'}), 'unity: scene save')
        self.assertEqual(_tool_label('mcp__unityMCP__script_eval', {'code': 'return 1;'}), 'unity: script_eval')
        self.assertEqual(_tool_label('mcp__unityMCP__manage_scene', None), 'unity: manage_scene')
        self.assertEqual(_tool_label('mcp__unityMCP__editor', {'command': 'x' * 41}), 'unity: editor')
        self.assertEqual(_tool_label('Edit', {'file_path': 'C:/game/Assets/Hero.cs'}), 'Edit Hero.cs')


if __name__ == '__main__':
    unittest.main()
