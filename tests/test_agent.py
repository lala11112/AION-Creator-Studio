import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio.agent import ALLOWED_TOOLS, parse_summary, run_claude, unity_mcp_config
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

    def test_unity_mcp_config_uses_installed_package_version(self):
        package = self.root / 'Library' / 'PackageCache' / 'com.coplaydev.unity-mcp@abc'
        package.mkdir(parents=True)
        (package / 'package.json').write_text('{"name": "com.coplaydev.unity-mcp", "version": "10.1.2"}', encoding='utf-8')
        config = unity_mcp_config(self.root, uvx='C:/tools/uvx.exe')
        server = config['mcpServers']['unityMCP']
        self.assertEqual(server['command'], 'C:/tools/uvx.exe')
        self.assertIn('mcpforunityserver==10.1.2', server['args'])
        with self.assertRaises(Invalid):
            unity_mcp_config(self.root / 'missing', uvx='C:/tools/uvx.exe')


if __name__ == '__main__':
    unittest.main()
