import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from studio import unity_drive
from studio.store import Invalid


class Done:
    def __init__(self, code, text):
        self.returncode, self.stdout, self.stderr = code, text.encode('utf-8'), b''


class Refuse:
    def __init__(self, message):
        self.message = message


class Cli:
    """A stand-in for the Unity CLI process (subprocess.run): the Editor behind it is a few fields, every command is
    written down, and no real `unity` is ever started."""

    def __init__(self):
        self.calls, self.envs = [], []
        self.play = 'stopped'
        self.enters_play = True
        self.recorder = True
        self.compiled = {'status': 'up_to_date'}
        self.run_tests = None                       # or Refuse(...)
        self.statuses = [{'status': 'running'}, {'status': 'completed', 'summary': {'total': 2, 'passed': 2, 'failed': 0}, 'results': []}]
        self.started = '1|1|6000.3.22f1|5.1.7|'
        self.watch = ['11', '11', '01']
        self.output = None                          # the file the "recorder" leaves when it is stopped
        self.gone = False

    def __call__(self, args, **kwargs):
        if self.gone:
            raise OSError('no such program')
        self.envs.append(kwargs.get('env') or {})
        command = args[2:-3]
        self.calls.append(command)
        key = ' '.join(command[:2])
        answer = self.answer(key, command)
        if isinstance(answer, Refuse):
            return Done(1, json.dumps({'success': False, 'command': 'command', 'data': None,
                                       'errors': [{'code': 'INVALID_COMMAND_ARGS', 'message': answer.message}]}))
        return Done(0, json.dumps(answer))

    def answer(self, key, command):
        if key == 'editor status':
            return {'status': 'ready', 'playMode': self.play}
        if key == 'editor.playmode start':
            self.play = 'playing' if self.enters_play else 'stopped'
            return {'ok': True}
        if key == 'editor.playmode stop':
            self.play = 'stopped'
            return {'ok': True}
        if key == 'script recompile':
            return self.compiled
        if key == 'test run':
            return self.run_tests
        if key == 'test status':
            return self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if key == 'script eval':
            code = command[command.index('--code') + 1]
            if code == unity_drive.HAS_RECORDER:
                return self.recorder
            if code == unity_drive.WATCH:
                return self.watch.pop(0) if len(self.watch) > 1 else self.watch[0]
            if code == unity_drive.STOP:
                if self.output:
                    Path(self.output).write_bytes(b'mp4')
                return 'ok'
            return self.started
        return None

    def keys(self):
        return [' '.join(command[:2]) for command in self.calls]


class UnityDriveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cli = Cli()
        self.editor = unity_drive.Editor(self.root / 'game', exe=Path('C:/u/unity.exe'), run=self.cli)
        self.output = self.root / 'media' / 'clip.mp4'

    def request(self, **more):
        return {'id': 'r1', 'kind': 'capture', 'output': str(self.output), 'seconds': 8.0, 'width': 1920, 'height': 1080, 'fps': 60,
                'demoMenu': '딸깍/점프 시연', **more}

    def checked(self, **more):
        return unity_drive.run_tests(self.root / 'game', editor=self.editor, pause=lambda seconds: None, **more)

    def film(self, request=None, **more):
        return unity_drive.film(self.root / 'game', request or self.request(), editor=self.editor, pause=lambda seconds: None, **more)

    # ---- the command line ----

    def test_a_command_goes_to_this_games_editor_and_its_answer_is_read(self):
        self.assertEqual(self.editor.command('editor', 'status'), {'status': 'ready', 'playMode': 'stopped'})
        self.assertEqual(self.cli.calls, [['editor', 'status']])
        seen = []
        unity_drive.Editor(self.root / 'game', exe=Path('C:/u/unity.exe'), run=lambda args, **kw: seen.append(args) or Done(0, 'null')).command('test', 'run')
        self.assertEqual(seen[0], [str(Path('C:/u/unity.exe')), 'command', 'test', 'run', '--project-path', str(self.root / 'game'), '--result-only'])
        self.assertEqual((self.cli.envs[0]['UNITY_NON_INTERACTIVE'], self.cli.envs[0]['UNITY_NO_BANNER']), ('1', '1'))

    def test_the_editors_own_refusal_is_passed_on(self):
        self.cli.run_tests = Refuse('에디터 보고: No EditMode tests found.')
        with self.assertRaises(Invalid) as raised:
            self.editor.command('test', 'run')
        self.assertEqual(str(raised.exception), '에디터 보고: No EditMode tests found.')

    def test_an_editor_that_is_not_there_reads_as_not_open(self):
        self.cli.gone = True
        with self.assertRaises(Invalid) as raised:
            self.editor.command('editor', 'status')
        self.assertEqual(str(raised.exception), unity_drive.NOT_OPEN)
        self.cli.gone = False
        with self.assertRaises(Invalid) as raised:   # no Unity CLI on this PC
            unity_drive.Editor(self.root / 'game', exe=False, run=self.cli).command('editor', 'status')
        self.assertEqual((str(raised.exception), self.cli.calls), (unity_drive.NOT_OPEN, []))

    def test_a_game_is_driven_only_with_the_package_and_the_cli(self):
        game = self.root / 'game'
        (game / 'Packages').mkdir(parents=True)
        self.assertFalse(unity_drive.can_drive(game, cli='C:/u/unity.exe'))
        (game / 'Packages' / 'manifest.json').write_text('{"dependencies": {"com.unity.pipeline": "1.0.1"}}', encoding='utf-8')
        self.assertTrue(unity_drive.can_drive(game, cli='C:/u/unity.exe'))
        self.assertFalse(unity_drive.can_drive(game, cli=False))

    # ---- tests ----

    def test_the_tests_are_compiled_run_and_read(self):
        result = self.checked()
        self.assertEqual(result, {'ok': True, 'passed': 2, 'failed': 0, 'failures': '', 'error': ''})
        self.assertIn(['test', 'run', '--mode', 'all', '--async-tests', '--timeout', '600'], self.cli.calls)
        keys = self.cli.keys()
        self.assertLess(keys.index('script recompile'), keys.index('test run'))
        # Kept ticking while it works, and that is turned off again at the end.
        self.assertEqual(self.cli.calls[1], ['editor', 'set_auto_tick', '--enabled', 'true'])
        self.assertEqual(self.cli.calls[-1], ['editor', 'set_auto_tick', '--enabled', 'false'])

    def test_a_failing_test_is_named_with_its_reason(self):
        self.cli.statuses = [{'status': 'completed', 'summary': {'total': 3, 'passed': 2, 'failed': 1}, 'results': [
            {'fullName': 'JumpTests.LandsOnPlatform', 'status': 'Failed', 'message': '  Expected: 1\n  But was: 0'},
            {'fullName': 'JumpTests.Jumps', 'status': 'Passed', 'message': None}]}]
        result = self.checked()
        self.assertEqual((result['ok'], result['passed'], result['failed']), (False, 2, 1))
        self.assertEqual(result['failures'], 'JumpTests.LandsOnPlatform: Expected: 1\n  But was: 0')

    def test_code_that_does_not_compile_is_not_tested(self):
        self.cli.compiled = {'status': 'completed', 'compilationFailed': True, 'failed': True,
                             'errors': [{'message': 'Assets/Scripts/Jump.cs(3,1): error CS1002: ; expected'}]}
        result = self.checked()
        self.assertEqual((result['ok'], result['error']), (False, '스크립트에 컴파일 오류가 있어요.'))
        self.assertIn('CS1002', result['failures'])
        self.assertNotIn('test run', self.cli.keys())

    def test_a_game_without_tests_is_a_run_of_zero(self):
        # build.py's own verdict: zero tests run is never a pass.
        self.cli.run_tests = Refuse('에디터 보고: No EditMode tests found.')
        result = self.checked()
        self.assertEqual((result['ok'], result['passed'], result['failed']), (True, 0, 0))

    def test_tests_wait_for_a_game_the_user_is_playing(self):
        self.cli.play = 'playing'
        result = self.checked()
        self.assertEqual((result['ok'], result['error']), (False, unity_drive.BUSY_PLAYING))
        # Their Play mode is not ended for them, and nothing else was touched.
        self.assertEqual((self.cli.play, self.cli.keys()), ('playing', ['editor status']))

    def test_a_run_that_ended_on_its_way_leaves_no_play_mode_on(self):
        game = self.root / 'game'
        self.assertTrue(unity_drive.play_stopped(game, editor=self.editor))
        self.cli.play = 'playing'   # the AI was trying its demo when the run ended
        self.assertFalse(unity_drive.play_stopped(game, editor=self.editor))
        unity_drive.calm(game, editor=self.editor)
        self.assertEqual((self.cli.play, self.cli.keys()[-2:]), ('stopped', ['editor.playmode stop', 'editor set_auto_tick']))
        # A game the CLI does not drive (no package in it) is neither asked nor touched; an Editor that is gone reads as
        # not stopped, so nothing of it is ended.
        before = len(self.cli.calls)
        self.assertFalse(unity_drive.play_stopped(game))
        unity_drive.calm(game)
        self.cli.gone = True
        self.assertFalse(unity_drive.play_stopped(game, editor=self.editor))
        unity_drive.calm(game, editor=self.editor)
        self.assertEqual(len(self.cli.calls), before)

    def test_tests_that_never_end_are_cancelled(self):
        self.cli.statuses = [{'status': 'running'}]
        result = self.checked(timeout=0)
        self.assertEqual((result['ok'], result['error']), (False, '테스트가 정해진 시간 안에 끝나지 않았어요.'))
        self.assertIn(['test', 'cancel'], self.cli.calls)

    def test_a_stop_cancels_the_tests(self):
        stop = threading.Event()
        stop.set()
        self.cli.statuses = [{'status': 'running'}]
        with self.assertRaises(Invalid):
            self.checked(cancel=stop)
        self.assertIn(['test', 'cancel'], self.cli.calls)
        self.assertEqual(self.cli.calls[-1], ['editor', 'set_auto_tick', '--enabled', 'false'])

    # ---- filming ----

    def test_the_recording_code_is_one_line_with_the_requests_values(self):
        code = unity_drive.start_code(Path('D:/media/my "clip"'), '딸깍/점프 "시연"', 7.5, (1920, 1080), 60, True)
        self.assertNotIn('\n', code)
        self.assertNotIn('@', code.replace('@"', ''))   # every placeholder was filled
        for part in ('OutputWidth = 1920, OutputHeight = 1080', 'SetRecordModeToFrameInterval(0, 450 - 1)', 'settings.FrameRate = 60',
                     'if (true)', '@"딸깍/점프 ""시연"""', 'my ""clip""'):
            self.assertIn(part, code)
        self.assertIn('if (false)', unity_drive.start_code('D:/x', '', 1, (1920, 1080), 60, False))

    def test_a_scene_is_filmed_in_play_mode_and_the_editor_is_left_as_it_was(self):
        self.cli.output = self.output
        result = self.film(self.request(hideUi=True))
        self.assertEqual(result, {'id': 'r1', 'ok': True, 'output': str(self.output), 'frames': 480, 'demoRan': True, 'uiHidden': True,
                                  'unityVersion': '6000.3.22f1', 'recorderVersion': '5.1.7'})
        keys = self.cli.keys()
        self.assertLess(keys.index('editor.playmode start'), keys.index('editor.playmode stop'))
        started = next(c for c in self.cli.calls if c[:2] == ['script', 'eval'] and 'StartRecording' in c[3])
        self.assertIn('@"딸깍/점프 시연"', started[3])
        self.assertIn(str(self.output.with_suffix('')).replace('"', '""'), started[3])   # Recorder adds .mp4 itself
        self.assertEqual((self.cli.play, self.cli.calls[-1]), ('stopped', ['editor', 'set_auto_tick', '--enabled', 'false']))

    def test_a_demo_menu_that_is_gone_is_reported_not_hidden(self):
        self.cli.output, self.cli.started = self.output, '1|0|6000.3.22f1|5.1.7|'
        result = self.film()
        self.assertEqual((result['ok'], result['demoRan'], result['uiHidden']), (True, False, False))

    def test_a_game_without_recorder_says_what_to_install(self):
        self.cli.recorder = False
        result = self.film()
        self.assertEqual((result['ok'], result['error']), (False, unity_drive.NO_RECORDER))
        self.assertNotIn('editor.playmode start', self.cli.keys())

    def test_a_game_that_cannot_enter_play_mode_is_not_filmed(self):
        self.cli.enters_play = False
        with mock.patch.object(unity_drive, 'PLAY_SECONDS', 0):
            result = self.film()
        self.assertFalse(result['ok'])
        self.assertIn('Play 모드로 들어가지 못했어요', result['error'])

    def test_a_recording_that_did_not_start_or_ended_early_fails_with_a_sentence(self):
        self.cli.started = '0|0|||not playing'
        self.assertIn('녹화를 시작하지 못했어요', self.film()['error'])
        self.cli.started, self.cli.watch, self.cli.play = '1|1|6000.3.22f1|5.1.7|', ['10'], 'stopped'
        self.assertEqual(self.film()['error'], '찍는 중에 Play 모드가 끝났어요.')
        self.cli.watch = ['11']
        self.assertEqual(self.film(timeout=0)['error'], '녹화가 정해진 시간 안에 끝나지 않았어요.')
        self.assertEqual(self.cli.play, 'stopped')

    def test_a_recording_that_left_no_file_is_not_a_clip(self):
        result = self.film()   # the stand-in recorder writes nothing
        self.assertEqual((result['ok'], result['error']), (False, '녹화 파일이 만들어지지 않았어요.'))

    def test_filming_does_not_end_a_play_mode_the_user_started(self):
        self.cli.play = 'playing'
        result = self.film()
        self.assertEqual((result['ok'], result['error']), (False, unity_drive.BUSY_PLAYING))
        self.assertEqual((self.cli.play, self.cli.keys()), ('playing', ['editor status']))

    def test_an_editor_that_is_gone_fails_the_clip_with_a_sentence(self):
        self.cli.gone = True
        result = self.film()
        self.assertEqual((result['ok'], result['error']), (False, unity_drive.NOT_OPEN))

    def test_a_stop_ends_the_filming(self):
        stop = threading.Event()
        self.cli.watch = ['11']
        original = self.cli.answer

        def answer(key, command):
            if key == 'script eval' and 'StartRecording' in command[3]:
                stop.set()
            return original(key, command)
        self.cli.answer = answer
        result = self.film(cancel=stop)
        self.assertEqual((result['ok'], result['error'], self.cli.play), (False, '촬영을 취소했어요.', 'stopped'))


if __name__ == '__main__':
    unittest.main()
