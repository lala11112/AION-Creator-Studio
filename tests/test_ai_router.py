import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import ai_router
from studio.ai import AIError
from studio.episode_prompts import draft_prompt
from studio.recipe import load_library
from studio.server import Studio
from studio.store import Invalid

try:
    from ai_fixture import FakeAI, legacy_settings
except ImportError:  # run as tests.test_ai_router
    from tests.ai_fixture import FakeAI, legacy_settings


def block(main='', model='', effort='', **parts):
    empty = {'ai': '', 'model': '', 'effort': ''}
    return {'main': main, 'model': model, 'effort': effort,
            'parts': {p: {**empty, **parts.get(p, {})} for p in ai_router.PARTS}}


class FakeCodex:
    provider = 'codex'

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class RecordingCodex:
    """A Codex service stand-in: records the keyword arguments of each call; 'wait' runs out the given limit the way
    the real session does (on the monotonic clock) and then fails, 'fail' fails at once."""
    provider = 'codex'

    def __init__(self, mode):
        self.mode, self.options = mode, []

    def _call(self, prompt, progress=None, cancel=None, effort=None, **options):
        self.options.append(options)
        if self.mode == 'wait':
            deadline = time.monotonic() + options['timeout']
            while time.monotonic() < deadline:
                time.sleep(.01)
        if self.mode in ('wait', 'fail'):
            raise AIError('AI operation timed out')
        return '{"ok": true}'

    structured = answer = _call


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class HangingProcess:
    """A Popen stand-in that never answers until released."""

    def __init__(self, stuck_stdin=False):
        self.release = threading.Event()
        self.returncode = None
        self.pid = 4242
        self.stuck_stdin = stuck_stdin
        test = self

        class Out:
            def __iter__(self):
                test.release.wait(10)
                return iter(())

            def read(self):
                test.release.wait(10)
                return ''

            def close(self):
                pass

        class In:
            def write(self, text):
                # A CLI that never reads its stdin: a prompt bigger than the pipe buffer blocks the write until the
                # process is stopped (bounded here, so the old code fails the test instead of hanging it).
                if test.stuck_stdin:
                    test.release.wait(5)
                    if test.release.is_set():
                        raise OSError('pipe closed')

            def close(self):
                pass

        self.stdin, self.stdout, self.stderr = In(), Out(), Out()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fake = FakeAI(answer={'ok': True})
        ai_router.FAKE = self.fake
        self.addCleanup(setattr, ai_router, 'FAKE', None)

    def studio(self, ai=None, root=None, settings=None):
        root = root or self.root / 'data'
        if ai is not None or settings is not None:
            root.mkdir(parents=True, exist_ok=True)
            value = settings if settings is not None else {'provider': 'codex', 'ai': ai}
            (root / 'settings.json').write_text(json.dumps(value), encoding='utf-8')
        studio = Studio(root, ai=FakeCodex(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(studio.jobs.shutdown)
        return studio

    def saved(self, studio):
        return json.loads((studio.root / 'settings.json').read_text(encoding='utf-8'))

    # Step 1: settings and resolving

    def test_resolve_follows_main_then_part(self):
        b = block('claude', 'opus', 'max')
        self.assertEqual(ai_router.resolve(b, 'draft'), {'ai': 'claude', 'model': 'opus', 'effort': 'max'})
        b['parts']['draft'] = {'ai': 'gemini'}
        self.assertEqual(ai_router.resolve(b, 'draft'), {'ai': 'gemini', 'model': '', 'effort': ''})
        b['parts']['draft'] = {'ai': 'claude', 'effort': 'high'}
        self.assertEqual(ai_router.resolve(b, 'draft'), {'ai': 'claude', 'model': 'opus', 'effort': 'high'})

    def test_run_fills_auto_effort(self):
        studio = self.studio(block('claude'))
        for part in ai_router.PARTS:
            ai_router.run(studio, part, 'prompt')
        self.assertEqual([r['effort'] for r in self.fake.received], ['medium', 'high', ''])
        self.assertEqual([r['model'] for r in self.fake.received], ['', '', ''])

    def test_auto_effort_is_used_only_when_the_user_chose_none(self):
        studio = self.studio(block('claude'))
        ai_router.run(studio, 'draft', 'prompt', auto_effort='low')
        ai_router.run(studio, 'draft', 'prompt')
        studio.settings['ai'] = block('claude', draft={'effort': 'high'})
        ai_router.run(studio, 'draft', 'prompt', auto_effort='low')
        self.assertEqual([r['effort'] for r in self.fake.received], ['low', ai_router.AUTO_EFFORT['draft'], 'high'])

    def codex_studio(self, mode='answer'):
        ai_router.FAKE = None
        studio = self.studio(block('codex'))
        studio.ai = RecordingCodex(mode)
        return studio

    def test_codex_gets_a_limit_only_when_asked(self):
        studio = self.codex_studio()
        ai_router.run(studio, 'draft', 'prompt', timeout=600)
        ai_router.run(studio, 'game', 'prompt', output='text', timeout=600)
        ai_router.run(studio, 'draft', 'prompt', codex_timeout=180)
        ai_router.run(studio, 'game', 'prompt', output='text', codex_timeout=180)
        self.assertEqual(studio.ai.options, [{}, {}, {'timeout': 180}, {'timeout': 180}])

    def test_codex_ending_at_its_limit_is_a_timeout(self):
        studio = self.codex_studio('wait')
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'prompt', codex_timeout=.2)
        self.assertEqual(caught.exception.code, 'timeout')
        self.assertEqual(str(caught.exception), 'Codex: ' + ai_router.TIMED_OUT)
        studio.ai.mode = 'fail'  # the same error before the limit keeps today's code and sentence
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'prompt', codex_timeout=30)
        self.assertEqual(caught.exception.code, 'failed')
        self.assertEqual(str(caught.exception), 'Codex: AI operation timed out')

    def test_legacy_settings_read_as_codex_text_claude_game(self):
        legacy_settings(self.root / 'data')
        studio = self.studio()
        self.assertEqual(ai_router.effective(studio)['main'], 'codex')
        self.assertEqual(ai_router.resolve(ai_router.effective(studio), 'game')['ai'], 'claude')
        self.assertEqual(ai_router.resolve(ai_router.effective(studio), 'draft')['ai'], 'codex')
        self.assertIs(ai_router.ai_state(studio)['legacy'], True)
        self.assertNotIn('ai', self.saved(studio))

    def test_new_install_stays_unset_after_first_save(self):
        root = self.root / 'fresh'
        self.studio(root=root).set_settings({'lastProjectId': ''})
        again = self.studio(root=root)
        state = ai_router.ai_state(again)
        self.assertIs(state['unset'], True)
        self.assertIs(state['legacy'], False)
        with self.assertRaises(AIError) as caught:
            ai_router.choose(again, 'topic')
        self.assertEqual((caught.exception.code, str(caught.exception)), ('ai_unset', '쓸 AI를 골라 주세요.'))
        self.assertEqual(self.fake.calls, [])

    def test_saving_other_settings_keeps_legacy(self):
        legacy_settings(self.root / 'data')
        studio = self.studio()
        studio.set_settings({'ttsVoices': {'Claude': 'Brian'}})
        self.assertNotIn('ai', self.saved(studio))
        self.assertTrue(studio.ai_legacy)
        again = self.studio()
        self.assertTrue(ai_router.ai_state(again)['legacy'])
        studio.set_settings({'ai': block('gemini')})
        self.assertEqual(self.saved(studio)['ai']['main'], 'gemini')
        self.assertFalse(ai_router.ai_state(studio)['legacy'])
        self.assertFalse(studio.public_settings()['aiLegacy'])

    def test_validate_refuses_unknown_values(self):
        self.assertEqual(ai_router.validate(block('claude', 'claude-opus-5-5[1m]', 'xhigh')),
                         block('claude', 'claude-opus-5-5[1m]', 'xhigh'))
        for bad in (block('gpt'), block('claude', effort='ultra'), block('claude', model='a b'),
                    {**block('claude'), 'parts': {'voice': {'ai': '', 'model': '', 'effort': ''}}},
                    {**block('claude'), 'extra': 1}, 'claude', block('claude', draft={'ai': 'gpt'})):
            with self.subTest(bad=bad), self.assertRaises(Invalid) as caught:
                ai_router.validate(bad)
            self.assertEqual(str(caught.exception), 'AI 설정을 확인해 주세요.')

    # Step 2: the router and the adapters

    def test_failure_calls_only_the_chosen_ai_once(self):
        studio = self.studio(block('claude', draft={'ai': 'gemini'}))
        self.fake.error = AIError('로그인이 만료됐어요.')
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'prompt')
        self.assertEqual((caught.exception.code, caught.exception.ai), ('failed', 'gemini'))
        self.assertTrue(str(caught.exception).startswith('Gemini: '), str(caught.exception))
        self.assertEqual(self.fake.calls, [('gemini', 'draft')])

    def test_not_connected_refuses_before_calling(self):
        studio = self.studio(block('gemini'))
        self.fake.statuses = {'gemini': 'login'}
        ai_router.check(studio, 'gemini')
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'prompt')
        self.assertEqual(caught.exception.code, 'ai_not_connected')
        self.assertEqual(str(caught.exception), 'Gemini가 연결돼 있지 않아요. 설정에서 쓸 AI를 골라 주세요.')
        self.assertEqual(self.fake.calls, [])

    def test_text_output_strips_one_fence(self):
        studio = self.studio(block('codex'))
        self.fake.answer = '```python\nprint(1)\n```'
        self.assertEqual(ai_router.run(studio, 'game', 'p', output='text'), 'print(1)')
        self.fake.answer = '```json\n{"a": 1}\n```'
        self.assertEqual(ai_router.run(studio, 'draft', 'p'), {'a': 1})
        self.fake.answer = 'not json'
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'p', output='json')
        self.assertEqual(caught.exception.code, 'invalid_output')
        self.assertTrue(str(caught.exception).startswith('Codex: '))

    def test_claude_args(self):
        work = Path('C:/w')
        self.assertEqual(ai_router.claude_text_args('claude.exe', work, '', ''), [
            'claude.exe', '-p', '--output-format', 'stream-json', '--verbose', '--tools', '', '--strict-mcp-config',
            '--mcp-config', str(work / 'mcp.json'), '--settings', str(work / 'settings.json'), '--no-session-persistence',
            '--permission-mode', 'dontAsk', '--max-turns', '2', '--safe-mode'])
        args = ai_router.claude_text_args('claude.exe', work, 'opus', 'high')
        self.assertEqual(args[-4:], ['--model', 'opus', '--effort', 'high'])

    def test_agy_args(self):
        self.assertEqual(ai_router.agy_text_args('agy.exe', '', '', 900, 'hello'), [
            'agy.exe', '--agent', 'aion-text', '--mode', 'plan', '--disable-slash-commands', '--output-format',
            'stream-json', '--print-timeout', '900s', '-p', 'hello'])
        self.assertEqual(ai_router.agy_text_args('agy.exe', 'gemini-4-pro', 'max', 30.5, 'hi')[-6:],
                         ['--model', 'gemini-4-pro', '--effort', 'max', '-p', 'hi'])

    def test_claude_work_folder_has_no_tools(self):
        work = self.root / 'job'
        ai_router.prepare_claude_folder(work)
        self.assertEqual(json.loads((work / 'mcp.json').read_text(encoding='utf-8')), {'mcpServers': {}})
        self.assertEqual(json.loads((work / 'settings.json').read_text(encoding='utf-8')), {'disableAllHooks': True})

    def test_gemini_work_folder_denies_every_tool(self):
        work = self.root / 'job'
        ai_router.prepare_agy_folder(work)
        agent = (work / '.agents' / 'agents' / 'aion-text.md').read_text(encoding='utf-8')
        header = agent.split('---')[1]
        for line in ('name: aion-text', 'tools: []', 'mainAgent: true', 'subagent: false', 'skills: []'):
            self.assertIn(line, header)
        hooks = json.loads((work / '.agents' / 'hooks.json').read_text(encoding='utf-8'))
        gate = next(iter(hooks.values()))
        self.assertIs(gate['enabled'], True)
        self.assertEqual(gate['PreToolUse'][0]['matcher'], '*')
        self.assertIn('agy_deny.py', gate['PreToolUse'][0]['hooks'][0]['command'])

    def test_gemini_deny_hook_runs_through_the_packaged_engine(self):
        import subprocess
        import sys
        work = self.root / 'job'
        with patch.object(sys, 'frozen', True, create=True), \
                patch.object(sys, 'executable', r'C:\Apps\AionBackend\AionBackend.exe'):
            ai_router.prepare_agy_folder(work)
        hooks = json.loads((work / '.agents' / 'hooks.json').read_text(encoding='utf-8'))
        command = next(iter(hooks.values()))['PreToolUse'][0]['hooks'][0]['command']
        self.assertEqual(command, subprocess.list2cmdline([r'C:\Apps\AionBackend\AionBackend.exe', '--agy-deny']))
        self.assertNotIn('agy_deny.py', command)

    def test_deny_hook_refuses(self):
        import subprocess
        import sys
        deny = Path(ai_router.__file__).with_name('agy_deny.py')
        done = subprocess.run([sys.executable, str(deny)], input='{"toolCall": {"name": "run_command"}}',
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(done.stdout)['decision'], 'deny')

    def test_read_claude_stream(self):
        lines = [json.dumps({'type': 'system', 'subtype': 'init', 'model': 'claude-opus-5-5'}),
                 'not json',
                 json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '{"a": 1}'}]}}),
                 json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': '{"a": 1}'})]
        self.assertEqual(ai_router.read_claude_stream(lines), '{"a": 1}')
        failed = lines[:3] + [json.dumps({'type': 'result', 'subtype': 'success', 'is_error': True, 'result': 'usage limit'})]
        with self.assertRaises(AIError) as caught:
            ai_router.read_claude_stream(failed)
        self.assertEqual(caught.exception.code, 'failed')
        with self.assertRaises(AIError) as caught:
            ai_router.read_claude_stream(lines[:3])
        self.assertEqual(caught.exception.code, 'failed')

    def test_a_refused_claude_job_reads_as_korean_sentences(self):
        def refused(result):
            with self.assertRaises(AIError) as caught:
                ai_router.read_claude_stream([json.dumps({'type': 'result', 'is_error': True, **result})])
            self.assertEqual(caught.exception.code, 'failed')
            return str(caught.exception)
        # Real run 2026-12-07: this English ran straight into "자동으로 다시 보내지 않았어요." with no full stop.
        ended = ('Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` '
                 'to sign in again, or use `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN for unattended jobs')
        self.assertEqual(refused({'subtype': 'success', 'result': ended}), ai_router.CLAUDE_LOGIN_AGAIN)
        self.assertEqual(refused({'subtype': 'success', 'result': 'Not logged in · Please run /login'}),
                         ai_router.CLAUDE_LOGIN_AGAIN)
        self.assertNotIn('authenticate', ai_router.CLAUDE_LOGIN_AGAIN)
        # Anything else keeps Claude Code's words, after ours and marked as its own.
        self.assertEqual(refused({'subtype': 'success', 'result': 'Claude AI usage  limit\nreached'}),
                         '답하지 못했어요. 자동으로 다시 보내지 않았어요. (알려 준 이유: Claude AI usage limit reached)')
        self.assertEqual(refused({'subtype': 'error_max_turns'}),
                         '답하지 못했어요. 자동으로 다시 보내지 않았어요. (알려 준 이유: error_max_turns)')
        self.assertEqual(refused({'subtype': 'success', 'result': ''}), '답하지 못했어요. 자동으로 다시 보내지 않았어요.')

    def test_read_claude_stream_refuses_tool_use(self):
        lines = [json.dumps({'type': 'assistant', 'message': {'content': [
                     {'type': 'tool_use', 'name': 'Read', 'input': {'file_path': 'C:/secret'}}]}}),
                 json.dumps({'type': 'result', 'subtype': 'success', 'is_error': False, 'result': '{"a": 1}'})]
        with self.assertRaises(AIError) as caught:
            ai_router.read_claude_stream(lines)
        self.assertEqual(caught.exception.code, 'tool_used')

    def agy_lines(self, *extra, model='gemini-4-pro', status='SUCCESS'):
        return [json.dumps({'event': 'init', 'init': {'model': model, 'tools': []}}), *map(json.dumps, extra),
                json.dumps({'event': 'result', 'result': {'status': status, 'response': '{"a": 1}'}})]

    def test_read_agy_stream_answer(self):
        self.assertEqual(ai_router.read_agy_stream(self.agy_lines(), 'gemini-4-pro'), '{"a": 1}')
        self.assertEqual(ai_router.read_agy_stream(self.agy_lines(), ''), '{"a": 1}')
        for lines in (self.agy_lines(status='FAILED'), self.agy_lines()[:1], self.agy_lines() + self.agy_lines()[1:]):
            with self.subTest(lines=lines), self.assertRaises(AIError) as caught:
                ai_router.read_agy_stream(lines, '')
            self.assertEqual(caught.exception.code, 'failed')

    def test_read_agy_stream_refuses_tool_event(self):
        for event in ({'event': 'tool_use', 'tool_use': {'name': 'run_command'}}, {'event': 'tool_result'},
                      {'event': 'step', 'step_update': {'step_type': 'tool'}},
                      {'event': 'step', 'step_update': {'step_type': 'text', 'subagent_info': {'name': 'x'}}}):
            with self.subTest(event=event), self.assertRaises(AIError) as caught:
                ai_router.read_agy_stream(self.agy_lines(event), '')
            self.assertEqual(caught.exception.code, 'tool_used')

    def test_read_agy_stream_model_mismatch(self):
        with self.assertRaises(AIError) as caught:
            ai_router.read_agy_stream(self.agy_lines(model='gemini-3-flash'), 'gemini-4-pro')
        self.assertEqual(caught.exception.code, 'failed')

    def real_process_studio(self, main, stuck_stdin=False):
        ai_router.FAKE = None
        studio = self.studio(block(main))
        launched, stopped = [], []

        def popen(args, **kwargs):
            launched.append(HangingProcess(stuck_stdin))
            return launched[-1]

        def stop(process):
            stopped.append(process)
            process.release.set()  # a stopped process closes its pipes

        self.addCleanup(lambda: [p.release.set() for p in launched])
        patches = [patch('studio.ai_router.subprocess.Popen', side_effect=popen),
                   patch('studio.ai_router._stop_tree', side_effect=stop),
                   patch('studio.ai_router.claude_exe', return_value='claude.exe'),
                   patch('studio.ai_router.agy_exe', return_value='agy.exe')]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return studio, launched, stopped

    def test_cancel_stops_process_tree(self):
        for main in ('claude', 'gemini'):
            with self.subTest(main=main):
                studio, launched, stopped = self.real_process_studio(main)
                cancel = threading.Event()
                threading.Timer(.3, cancel.set).start()
                with self.assertRaises(AIError) as caught:
                    ai_router.run(studio, 'draft', 'prompt', cancel=cancel)
                self.assertEqual(caught.exception.code, 'cancelled')
                self.assertEqual(stopped, launched)
                self.assertEqual(len(launched), 1)

    def test_timeout_stops_process_tree(self):
        studio, launched, stopped = self.real_process_studio('claude')
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'prompt', timeout=.3)
        self.assertEqual(caught.exception.code, 'timeout')
        self.assertEqual(str(caught.exception), 'Claude Code: 정해진 시간 안에 답하지 못했어요. 자동으로 다시 보내지 않았어요.')
        self.assertEqual(stopped, launched)

    def test_cancel_and_timeout_work_while_the_prompt_is_being_written(self):
        # Fix round 1: Claude Code gets the prompt on stdin; a CLI that never reads it must not hang the job.
        import time
        studio, launched, stopped = self.real_process_studio('claude', stuck_stdin=True)
        cancel = threading.Event()
        threading.Timer(.3, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'x' * 20000, cancel=cancel)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(caught.exception.code, 'cancelled')
        self.assertEqual(stopped, launched)
        started = time.monotonic()
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'x' * 20000, timeout=.3)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(caught.exception.code, 'timeout')
        self.assertEqual(stopped, launched)
        self.assertEqual(len(launched), 2)

    def test_only_a_real_exe_is_accepted(self):
        # Fix round 1: a .cmd/.bat found on PATH runs through cmd.exe, which would read the prompt's & | %VAR%.
        missing = self.root / 'none.exe'
        for found, accepted in (('C:/tools/agy.cmd', False), ('C:/tools/agy.BAT', False), ('C:/tools/agy', False),
                                ('C:/tools/agy.exe', True), ('C:/tools/agy.EXE', True)):
            with self.subTest(found=found), patch('studio.ai_router.AGY_EXE', missing), \
                    patch('studio.ai_router.CLAUDE_EXE', missing), \
                    patch('studio.ai_router.shutil.which', return_value=found):
                self.assertEqual(bool(ai_router.agy_exe()), accepted)
                self.assertEqual(bool(ai_router.claude_exe()), accepted)
        fixed = self.root / 'agy.cmd'
        fixed.write_text('', encoding='utf-8')
        with patch('studio.ai_router.AGY_EXE', fixed), patch('studio.ai_router.shutil.which', return_value=None):
            self.assertIsNone(ai_router.agy_exe())
        # A wrapper counts as not installed for the check, and a call refuses before any process starts.
        ai_router.FAKE = None
        studio = self.studio(block('gemini'))
        commands, launched = [], []
        with patch('studio.ai_router.AGY_EXE', missing), patch('studio.ai_router.CLAUDE_EXE', missing), \
                patch('studio.ai_router.shutil.which', return_value='C:/npm/agy.cmd'), \
                patch('studio.ai_router.run_cli', side_effect=lambda args, **k: commands.append(args)), \
                patch('studio.ai_router.subprocess.Popen', side_effect=lambda *a, **k: launched.append(a)):
            state = ai_router.check(studio, 'gemini')
            self.assertEqual(state['connections']['gemini']['status'], 'install')
            self.assertEqual(ai_router.check(studio, 'claude')['connections']['claude']['status'], 'install')
            studio.ai_connections = {}  # never checked: the call itself must refuse
            for main in ('gemini', 'claude'):
                studio.settings['ai'] = block(main)
                with self.assertRaises(AIError) as caught:
                    ai_router.run(studio, 'draft', 'a & del x | %PATH%')
                self.assertEqual(caught.exception.code, 'failed')
        self.assertEqual((commands, launched), ([], []))

    def test_long_prompt_refused_for_gemini(self):
        studio, launched, _ = self.real_process_studio('gemini')
        with self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'x' * 24001)
        self.assertEqual(caught.exception.code, 'too_long')  # F3: the game build turns this code into its own sentence
        self.assertTrue(str(caught.exception).startswith('Gemini: '))
        self.assertEqual(launched, [])
        recipe = {'skeleton': 'try_fail', 'fun': {'laugh': 45, 'tension': 25, 'achieve': 20, 'empathy': 10, 'learn': 0},
                  'principles': {'value_turn': 'strong'}, 'techniques': ['cold_open'], 'reason': '웃음 중심'}
        prompt = draft_prompt({'title': '공격력 999', 'logline': '거의 이겼는데'}, recipe, load_library(),
                              studio.episode.context(), note='짧게')
        self.assertLess(len(prompt), 24000)

    def test_model_starting_with_a_dash_is_refused(self):
        # F7: a hand-edited model such as "--x" would reach the CLI as a flag.
        for bad in ('--x', '-m'):
            for where in (block('claude', model=bad), block('claude', draft={'model': bad})):
                with self.subTest(bad=bad, where=where), self.assertRaises(Invalid) as caught:
                    ai_router.validate(where)
                self.assertEqual(str(caught.exception), 'AI 설정을 확인해 주세요.')
        self.assertEqual(ai_router.validate(block('gemini', 'gemini-3-pro'))['model'], 'gemini-3-pro')
        self.assertEqual(ai_router.validate(block('claude', 'a-b'))['model'], 'a-b')

    def test_wait_timeout_after_the_answer_never_shows_the_prompt(self):
        # F8: subprocess.TimeoutExpired carries the command line, which holds Gemini's whole prompt.
        import subprocess
        studio, launched, _ = self.real_process_studio('gemini')

        def wait(timeout=None):
            raise subprocess.TimeoutExpired(['agy.exe', '-p', 'SECRET PROMPT TEXT'], timeout)

        def popen(args, **kwargs):
            launched.append(HangingProcess())
            launched[-1].release.set()
            launched[-1].wait = wait
            return launched[-1]

        with patch('studio.ai_router.subprocess.Popen', side_effect=popen), self.assertRaises(AIError) as caught:
            ai_router.run(studio, 'draft', 'SECRET PROMPT TEXT')
        self.assertEqual(caught.exception.code, 'timeout')
        self.assertEqual(str(caught.exception), 'Gemini: ' + ai_router.TIMED_OUT)
        self.assertIsNone(caught.exception.__cause__.__cause__)
        self.assertNotIn('SECRET', str(caught.exception))

    def test_check_refuses_a_claude_login_that_has_ended(self):
        # Real run 2026-12-07: `auth status` said loggedIn: true for a login that had ended on 11-19, the check said
        # "확인했어요", and the first job failed with "this login reached its time limit and cannot be renewed".
        ai_router.FAKE = None
        studio = self.studio(block('claude'))
        claude = self.root / 'claude.exe'
        claude.write_text('', encoding='utf-8')
        answer = {'loggedIn': True, 'authMethod': 'claude.ai', 'apiProvider': 'firstParty', 'subscriptionType': 'max'}

        def checked(ends):
            reply = json.dumps({**answer, **({'loginExpiresAt': ends} if ends is not None else {})})
            with patch('studio.ai_router.run_cli', return_value=(0, reply)), patch('studio.ai_router.CLAUDE_EXE', claude):
                return ai_router.check(studio, 'claude')['connections']['claude']

        over = checked('2026-11-19T19:49:43.818Z')
        self.assertEqual((over['status'], over['message']), ('login', ai_router.CLAUDE_LOGIN_OVER))
        with self.assertRaises(AIError) as caught:  # so a job stops before it starts, with the settings to open
            ai_router.choose(studio, 'draft')
        self.assertEqual(caught.exception.code, 'ai_not_connected')
        # A later end, or no end that can be read, is not an ended login.
        for ends in ('2999-01-04T18:45:16.380Z', None, 'soon', 12, '2026-11-19T19:49:43'):
            self.assertEqual(checked(ends)['status'], 'ready', ends)
        self.assertEqual(ai_router.choose(studio, 'draft')['ai'], 'claude')

    def test_check_reads_login_only(self):
        ai_router.FAKE = None
        studio = self.studio(block('claude'))
        claude, agy = self.root / 'claude.exe', self.root / 'agy.exe'
        claude.write_text('', encoding='utf-8')
        agy.write_text('', encoding='utf-8')
        commands = []

        def run_cli(args, *, cwd, timeout, cancel=None):
            commands.append(list(args))
            if args[0] == claude:
                return 0, json.dumps({'loggedIn': True, 'authMethod': 'claude.ai', 'apiProvider': 'firstParty',
                                      'subscriptionType': 'max'})
            return 0, 'Available models\ngemini-4-pro  Gemini 4 Pro\ngemini-4-flash\nclaude-x  other\n'

        class Codex(FakeCodex):
            _status_cache = 'old'

            def _command(self):
                return ['codex.exe']

            def status(self):
                self.cache_seen = self._status_cache
                return {'available': False}

        studio.ai = Codex()
        with patch('studio.ai_router.run_cli', side_effect=run_cli), patch('studio.ai_router.CLAUDE_EXE', claude), \
                patch('studio.ai_router.AGY_EXE', agy):
            state = ai_router.check(studio, None)
        self.assertEqual(commands, [[claude, 'auth', 'status', '--json'], [agy, 'models']])
        self.assertIsNone(studio.ai.cache_seen)
        connections = state['connections']
        self.assertEqual({k: v['status'] for k, v in connections.items()},
                         {'claude': 'ready', 'codex': 'login', 'gemini': 'ready'})
        self.assertEqual([m['id'] for m in connections['gemini']['models']], ['gemini-4-pro', 'gemini-4-flash'])
        self.assertEqual(connections['claude']['efforts'], ['low', 'medium', 'high', 'xhigh', 'max'])
        self.assertEqual([m['id'] for m in connections['claude']['models']], ['fable', 'opus', 'sonnet', 'haiku'])
        self.assertIs(connections['claude']['freeModel'], True)
        self.assertTrue(connections['claude']['checkedAt'])
        saved = json.loads((studio.root / 'ai-choice' / 'connections.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['gemini']['status'], 'ready')
        # Missing programs are "install"; nothing is started for them.
        commands.clear()
        with patch('studio.ai_router.run_cli', side_effect=run_cli), \
                patch('studio.ai_router.CLAUDE_EXE', self.root / 'none.exe'), \
                patch('studio.ai_router.AGY_EXE', self.root / 'none.exe'), \
                patch('studio.ai_router.shutil.which', return_value=None):
            state = ai_router.check(studio, 'claude')
            self.assertEqual(state['connections']['claude']['status'], 'install')
            state = ai_router.check(studio, 'gemini')
            self.assertEqual(state['connections']['gemini']['status'], 'install')
        self.assertEqual(commands, [])
        # A new Studio reads the record back, and a missing program refuses before any call.
        again = self.studio()
        self.assertEqual(ai_router.ai_state(again)['connections']['claude']['status'], 'install')
        with self.assertRaises(AIError) as caught:
            ai_router.choose(again, 'draft')
        self.assertEqual(caught.exception.code, 'ai_not_connected')

    def test_check_uses_fake_and_refuses_unknown_ai(self):
        studio = self.studio(block('claude'))
        state = ai_router.check(studio, None)
        self.assertEqual(self.fake.checks, ['claude', 'codex', 'gemini'])
        self.assertEqual(state['connections']['codex']['status'], 'ready')
        with self.assertRaises(Invalid):
            ai_router.check(studio, 'gpt')

    def test_state_shape(self):
        studio = self.studio(block('claude', 'opus', draft={'ai': 'gemini'}))
        state = ai_router.ai_state(studio)
        self.assertEqual(set(state), {'ai', 'legacy', 'unset', 'resolved', 'connections'})
        self.assertEqual(state['resolved']['draft'], {'ai': 'gemini', 'label': 'Gemini', 'model': '', 'effort': ''})
        self.assertEqual(state['resolved']['topic'], {'ai': 'claude', 'label': 'Claude Code', 'model': 'opus', 'effort': ''})
        self.assertEqual(state['connections']['codex']['status'], 'unchecked')
        self.assertEqual(self.fake.calls + self.fake.checks, [])

    def test_readiness_row(self):
        for game, ok, message in (('claude', True, 'Claude Code가 준비돼 있어요. 게임은 Claude Code가 고쳐요.'),
                                  ('codex', False, ai_router.UNITY_ONLY), ('gemini', False, ai_router.UNITY_ONLY)):
            with self.subTest(game=game):
                studio = self.studio(block('claude', game={'ai': game}), root=self.root / game)
                self.assertEqual(ai_router.readiness_row(studio), {'id': 'ai', 'ok': ok, 'message': message})
        studio = self.studio(root=self.root / 'fresh')
        self.assertEqual(ai_router.readiness_row(studio), {'id': 'ai', 'ok': False, 'message': '쓸 AI를 골라 주세요.'})


if __name__ == '__main__':
    unittest.main()
