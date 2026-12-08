import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from studio import ai_router, setup_tools
from studio.server import Studio
from studio.store import Invalid

try:
    from ai_fixture import FakeAI
except ImportError:  # run as tests.test_setup_tools
    from tests.ai_fixture import FakeAI


class FakeCodex:
    provider = 'codex'

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class Runner:
    """setup_tools.RUNNER: no installer and no window. `absent` are the programs not on the PC; an install puts the
    program there (an AI then still has to sign in), unless it is in `broken`."""

    def __init__(self, fake, absent=(), broken=()):
        self.fake, self.absent, self.broken = fake, set(absent), set(broken)
        self.installed, self.logins = [], []
        self.hold = None

    def present(self, tool):
        return None if tool in ai_router.AIS else tool not in self.absent

    def install(self, tool, progress, cancel):
        self.installed.append(tool)
        progress(.5, '설치 중')
        if self.hold is not None:
            self.hold.wait(5)
        if tool in self.broken:
            return
        self.absent.discard(tool)
        if tool in ai_router.AIS:
            self.fake.statuses[tool] = 'login'

    def login(self, tool):
        self.logins.append(tool)


class Proc:
    """A Popen stand-in that ends after `polls` looks: never a real installer or window in tests."""

    def __init__(self, polls=1, code=0):
        self.polls, self.returncode, self.code = polls, None, code

    def poll(self):
        self.polls -= 1
        if self.polls < 0:
            self.returncode = self.code
        return self.returncode


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.fake = FakeAI(statuses={'claude': 'install', 'codex': 'install', 'gemini': 'install'})
        ai_router.FAKE = self.fake
        self.addCleanup(setattr, ai_router, 'FAKE', None)
        self.runner = Runner(self.fake)
        setup_tools.RUNNER = self.runner
        self.addCleanup(setattr, setup_tools, 'RUNNER', None)

    def studio(self, ai=None):
        root = self.root / 'data'
        if ai is not None:
            root.mkdir(parents=True, exist_ok=True)
            (root / 'settings.json').write_text(json.dumps({'provider': 'codex', 'ai': ai}), encoding='utf-8')
        studio = Studio(root, ai=FakeCodex(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(studio.jobs.shutdown)
        return studio

    def block(self, main='', **parts):
        empty = {'ai': '', 'model': '', 'effort': ''}
        return {'main': main, 'model': '', 'effort': '', 'parts': {p: {**empty, **parts.get(p, {})} for p in ai_router.PARTS}}

    def wait(self, studio, job):
        for _ in range(400):
            state = studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.02)
        self.fail('the job did not end')

    def item(self, state, tool):
        return next(item for item in state['items'] if item['id'] == tool)

    # ---- what is needed and what is missing ----

    def test_a_new_install_needs_claude_code_and_the_video_tool(self):
        studio = self.studio()
        state = setup_tools.state(studio)
        self.assertEqual([item['id'] for item in state['items']], list(setup_tools.TOOLS))
        self.assertEqual([item['id'] for item in state['items'] if item['needed']], ['claude', 'ffmpeg'])
        self.assertTrue(state['unset'])
        # Nothing was looked at yet: no AI is called missing before its own check said so.
        self.assertEqual((self.item(state, 'claude')['status'], state['missing'], self.fake.checks), ('unchecked', [], []))

    def test_missing_lists_only_what_is_needed(self):
        self.runner.absent = {'ffmpeg', 'obs'}
        studio = self.studio()
        state = setup_tools.check(studio)
        self.assertEqual(state['missing'], ['claude', 'ffmpeg'])
        self.assertEqual((self.item(state, 'obs')['status'], self.item(state, 'obs')['needed']), ('install', False))
        self.assertEqual(self.item(state, 'ffmpeg')['message'], '영상 도구(FFmpeg)가 이 PC에 없어요.')
        self.assertEqual(self.item(state, 'claude')['message'], 'Claude Code가 이 PC에 없어요.')

    def test_a_unity_series_also_needs_git_uv_and_obs(self):
        studio = self.studio()
        game = self.root / 'game'
        game.mkdir()
        studio.series.create({'name': '달빛 점프', 'gameProjectPath': str(game)})
        needed = [item['id'] for item in setup_tools.state(studio)['items'] if item['needed']]
        self.assertEqual(needed, ['claude', 'ffmpeg', 'git', 'uv', 'obs'])

    def test_a_game_driven_through_unitys_own_server_does_not_need_uv(self):
        studio = self.studio()
        game = self.root / 'game'
        (game / 'Packages').mkdir(parents=True)
        (game / 'Packages' / 'manifest.json').write_text('{"dependencies": {"com.unity.pipeline": "1.0.1"}}', encoding='utf-8')
        studio.series.create({'name': '달빛 점프', 'gameProjectPath': str(game)})

        def needed():
            return [item['id'] for item in setup_tools.state(studio)['items'] if item['needed']]
        # uv only runs the MCP for Unity server: with the Unity CLI here and Unity's package in the game it is not used.
        with mock.patch('studio.agent.unity_exe', return_value=Path('C:/u/unity.exe')):
            self.assertEqual(needed(), ['claude', 'ffmpeg', 'git', 'obs'])
        with mock.patch('studio.agent.unity_exe', return_value=None):
            self.assertEqual(needed(), ['claude', 'ffmpeg', 'git', 'uv', 'obs'])

    def test_the_ais_the_settings_use_are_the_needed_ones(self):
        studio = self.studio(self.block('codex', draft={'ai': 'gemini'}))
        state = setup_tools.state(studio)
        self.assertEqual([item['id'] for item in state['items'] if item['ai'] and item['needed']], ['codex', 'gemini'])
        self.assertFalse(state['unset'])

    def test_a_failed_check_reads_as_a_login_to_do(self):
        self.fake.statuses['claude'] = 'error'
        studio = self.studio()
        state = setup_tools.check(studio, 'claude')
        self.assertEqual((self.item(state, 'claude')['status'], state['missing']), ('login', ['claude']))

    # ---- looking again ----

    def test_the_quiet_look_checks_only_the_ais_in_use(self):
        studio = self.studio(self.block('gemini'))
        setup_tools.check(studio, scope='used')
        self.assertEqual(self.fake.checks, ['gemini'])
        setup_tools.check(studio)
        self.assertEqual(self.fake.checks, ['gemini', 'claude', 'codex', 'gemini'])

    def test_with_no_ai_chosen_a_connected_one_becomes_the_main(self):
        self.fake.statuses.update(claude='login', codex='ready', gemini='ready')
        studio = self.studio()
        state = setup_tools.check(studio, scope='used')
        # Only Claude Code was looked at, and it is not signed in: nothing to choose yet.
        self.assertEqual((state['adopted'], state['unset']), (None, True))
        state = setup_tools.check(studio)
        self.assertEqual((state['adopted'], state['unset']), ('codex', False))
        self.assertEqual(json.loads((studio.root / 'settings.json').read_text(encoding='utf-8'))['ai']['main'], 'codex')
        # A choice is never replaced.
        self.fake.statuses['claude'] = 'ready'
        self.assertIsNone(setup_tools.check(studio)['adopted'])
        self.assertEqual(ai_router.effective(studio)['main'], 'codex')

    def test_the_ai_just_set_up_is_preferred(self):
        self.fake.statuses.update(claude='ready', gemini='ready')
        studio = self.studio()
        setup_tools.check(studio, 'claude')
        self.assertEqual(ai_router.effective(studio)['main'], 'claude')
        other = Studio(self.root / 'other', ai=FakeCodex(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(other.jobs.shutdown)
        ai_router.check(other)
        self.assertEqual(setup_tools.adopt_main(other, prefer='gemini'), 'gemini')

    def test_an_earlier_users_ais_are_left_alone(self):
        root = self.root / 'data'
        root.mkdir(parents=True)
        (root / 'settings.json').write_text(json.dumps({'provider': 'codex'}), encoding='utf-8')
        self.fake.statuses.update(claude='ready', codex='ready')
        studio = self.studio()
        state = setup_tools.check(studio)
        self.assertEqual((state['adopted'], state['unset']), (None, False))
        self.assertNotIn('ai', json.loads((root / 'settings.json').read_text(encoding='utf-8')))
        self.assertEqual([i['id'] for i in state['items'] if i['ai'] and i['needed']], ['claude', 'codex'])

    def test_an_unknown_tool_is_refused(self):
        studio = self.studio()
        for call in (lambda: setup_tools.check(studio, 'node'), lambda: setup_tools.install(studio, 'node'),
                     lambda: setup_tools.install(studio, None), lambda: setup_tools.login(studio, 'node'),
                     lambda: setup_tools.login(studio, 'ffmpeg'), lambda: setup_tools.install(studio, ['claude'])):
            with self.assertRaises(Invalid):
                call()
        self.assertEqual((self.runner.installed, self.runner.logins), ([], []))

    # ---- installing ----

    def test_installing_an_ai_ends_at_its_sign_in(self):
        studio = self.studio()
        started = setup_tools.install(studio, 'claude')
        self.assertEqual((started['tool'], started['job']['kind']), ('claude', 'setup-install'))
        done = self.wait(studio, started['job'])
        self.assertEqual((done['status'], done['result']), ('succeeded', {'tool': 'claude', 'status': 'login'}))
        self.assertEqual(self.runner.installed, ['claude'])
        state = setup_tools.state(studio)
        self.assertEqual((self.item(state, 'claude')['status'], state['unset']), ('login', True))

    def test_an_ai_that_is_already_signed_in_is_chosen_right_after_its_install(self):
        studio = self.studio()
        runner = self.runner

        def install(tool, progress, cancel):
            runner.fake.statuses[tool] = 'ready'
        runner.install = install
        done = self.wait(studio, setup_tools.install(studio, 'gemini')['job'])
        self.assertEqual(done['result'], {'tool': 'gemini', 'status': 'ready'})
        self.assertEqual(ai_router.effective(studio)['main'], 'gemini')

    def test_an_install_that_left_nothing_fails_with_a_sentence(self):
        self.runner.broken = {'claude', 'ffmpeg'}
        self.runner.absent = {'ffmpeg'}
        studio = self.studio()
        done = self.wait(studio, setup_tools.install(studio, 'claude')['job'])
        self.assertEqual((done['status'], done['error']), ('failed', 'Claude Code 설치에 실패했어요. 인터넷 연결을 확인하고 다시 눌러 주세요.'))
        done = self.wait(studio, setup_tools.install(studio, 'ffmpeg')['job'])
        self.assertEqual(done['status'], 'failed')
        self.assertIn('영상 도구 설치는 끝났는데', done['error'])

    def test_a_program_is_installed_and_found(self):
        self.runner.absent = {'git'}
        studio = self.studio()
        done = self.wait(studio, setup_tools.install(studio, 'git')['job'])
        self.assertEqual((done['status'], done['result']), ('succeeded', {'tool': 'git', 'status': 'ready'}))
        self.assertEqual(self.item(setup_tools.state(studio), 'git')['status'], 'ready')

    def test_one_install_at_a_time(self):
        self.runner.hold = threading.Event()
        studio = self.studio()
        first = setup_tools.install(studio, 'claude')
        with self.assertRaises(Invalid) as refused:
            setup_tools.install(studio, 'codex')
        self.assertEqual(str(refused.exception), setup_tools.BUSY)
        for _ in range(200):
            if self.runner.installed:
                break
            time.sleep(.01)
        state = setup_tools.state(studio)
        self.assertEqual((self.item(state, 'claude')['jobId'], self.item(state, 'codex')['jobId']), (first['job']['id'], None))
        self.runner.hold.set()
        self.wait(studio, first['job'])
        self.assertIsNone(self.item(setup_tools.state(studio), 'claude')['jobId'])

    def test_a_stand_in_ai_alone_never_reaches_a_real_installer_or_window(self):
        setup_tools.RUNNER = None
        studio = self.studio()
        with mock.patch.object(setup_tools.subprocess, 'Popen', side_effect=AssertionError('a real process')):
            done = self.wait(studio, setup_tools.install(studio, 'claude')['job'])
            self.assertEqual((done['status'], done['error']), ('failed', setup_tools.PRACTICE))
            with self.assertRaises(Invalid):
                setup_tools.login(studio, 'claude')

    # ---- signing in ----

    def test_a_sign_in_goes_to_the_stand_in(self):
        studio = self.studio()
        self.assertEqual(setup_tools.login(studio, 'gemini'), {'tool': 'gemini', 'opened': True})
        self.assertEqual(self.runner.logins, ['gemini'])


class CommandTest(unittest.TestCase):
    """The real commands, with every process replaced."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def studio(self):
        studio = Studio(self.root / 'data', ai=FakeCodex(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(studio.jobs.shutdown)
        return studio

    def test_the_makers_own_install_lines(self):
        for tool, url in (('claude', 'https://claude.ai/install.ps1'), ('codex', 'https://chatgpt.com/codex/install.ps1'),
                          ('gemini', 'https://antigravity.google/cli/install.ps1')):
            command = setup_tools.install_command(tool)
            self.assertEqual((command[0], command[-2:]), ('powershell.exe', ['-Command', f'irm {url} | iex']))
            self.assertIn('-NonInteractive', command)

    def test_the_other_programs_come_from_winget(self):
        ids = {'ffmpeg': 'Gyan.FFmpeg', 'git': 'Git.Git', 'uv': 'astral-sh.uv', 'obs': 'OBSProject.OBSStudio'}
        for tool, package in ids.items():
            command = setup_tools.install_command(tool, which=lambda name: 'C:/w/winget.exe')
            self.assertEqual(command[:6], ['C:/w/winget.exe', 'install', '--id', package, '-e', '--source'])
            self.assertIn('--disable-interactivity', command)
        with self.assertRaises(Invalid) as refused:
            setup_tools.install_command('git', which=lambda name: None)
        self.assertEqual(str(refused.exception), setup_tools.NO_WINGET)

    def test_every_tool_has_its_words_and_one_way_to_install(self):
        for tool in setup_tools.TOOLS:
            spec = setup_tools.SPEC[tool]
            self.assertTrue(all(spec.get(key) for key in ('label', 'maker', 'why', 'missing', 'page', 'seconds')), tool)
            self.assertEqual(bool(spec.get('script')) + bool(spec.get('winget')), 1, tool)
            self.assertTrue(spec['page'].startswith('https://'), tool)
        self.assertEqual(set(setup_tools.LOGIN), set(ai_router.AIS))

    def test_the_sign_in_line_runs_the_program_itself_and_waits(self):
        exe = "C:/Users/O'Neil & Co/.local/bin/claude.exe"
        command = setup_tools.login_command('claude', exe)
        self.assertEqual(command[:3], ['powershell.exe', '-NoProfile', '-Command'])
        self.assertTrue(command[3].startswith("& 'C:/Users/O''Neil & Co/.local/bin/claude.exe' auth login; Read-Host '"))
        self.assertIn("codex.exe' login; Read-Host", setup_tools.login_command('codex', 'C:/x/codex.exe')[3])
        self.assertIn("& 'C:/x/agy.exe'; Read-Host", setup_tools.login_command('gemini', 'C:/x/agy.exe')[3])

    def test_the_path_is_merged_without_repeats(self):
        sep = os.pathsep
        merged = setup_tools.merged_path(f'C:\\Windows{sep}C:\\Tools\\', ['c:\\windows\\', 'C:\\Users\\me\\.local\\bin', 'C:\\Tools', ''])
        self.assertEqual(merged.split(sep), ['C:\\Windows', 'C:\\Tools\\', 'C:\\Users\\me\\.local\\bin'])
        self.assertEqual(setup_tools.merged_path('', ['C:\\a']), 'C:\\a')

    def test_refreshing_keeps_what_was_there(self):
        with mock.patch.dict(os.environ, {'PATH': 'C:\\one'}):
            setup_tools.refresh_path(read=lambda: ['C:\\two', 'C:\\one'])
            self.assertEqual(os.environ['PATH'].split(os.pathsep), ['C:\\one', 'C:\\two'])

    def test_ffmpeg_is_found_where_winget_keeps_it(self):
        local = self.root / 'Local'
        nothing = lambda name: None
        self.assertIsNone(setup_tools.find_ffmpeg(env={'LOCALAPPDATA': str(local)}, which=nothing))
        self.assertIsNone(setup_tools.find_ffmpeg(env={}, which=nothing))
        packed = local / 'Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.0.2-full_build/bin'
        packed.mkdir(parents=True)
        (packed / 'ffmpeg.exe').write_bytes(b'')
        self.assertEqual(setup_tools.find_ffmpeg(env={'LOCALAPPDATA': str(local)}, which=nothing), packed / 'ffmpeg.exe')
        links = local / 'Microsoft/WinGet/Links'
        links.mkdir(parents=True)
        (links / 'ffmpeg.exe').write_bytes(b'')
        self.assertEqual(setup_tools.find_ffmpeg(env={'LOCALAPPDATA': str(local)}, which=nothing), links / 'ffmpeg.exe')
        self.assertEqual(setup_tools.find_ffmpeg(env={}, which=lambda name: 'C:/f/ffmpeg.exe'), Path('C:/f/ffmpeg.exe'))

    def test_an_ffmpeg_installed_later_is_taken_up(self):
        studio = self.studio()
        found = self.root / 'bin' / 'ffmpeg.exe'
        found.parent.mkdir()
        found.write_bytes(b'')
        found.with_name('ffprobe.exe').write_bytes(b'')
        media = type('Media', (), {'ffmpeg': 'C:/none/ffmpeg.exe', 'ffprobe': 'C:/none/ffprobe.exe', '_encoder': 'x', 'config': {}})()
        studio.media = media
        with mock.patch.object(setup_tools, 'find_ffmpeg', return_value=found):
            setup_tools.adopt_ffmpeg(studio)
        self.assertEqual((media.ffmpeg, media.ffprobe, media._encoder), (str(found), str(found.with_name('ffprobe.exe')), None))
        # One that works is never replaced.
        with mock.patch.object(setup_tools, 'find_ffmpeg', side_effect=AssertionError('looked again')):
            setup_tools.adopt_ffmpeg(studio)

    def test_the_installer_runs_hidden_into_a_log_and_can_be_stopped(self):
        studio = self.studio()
        started = []

        def popen(args, **options):
            started.append((args, options))
            return Proc(polls=2)
        seen = []
        with mock.patch.object(setup_tools.subprocess, 'Popen', side_effect=popen), \
                mock.patch.object(setup_tools, '_stop_tree') as stop, mock.patch.object(setup_tools.time, 'sleep'):
            code = setup_tools._run_installer(studio, 'codex', lambda fraction, message: seen.append((fraction, message)), None)
        args, options = started[0]
        self.assertEqual((code, args), (0, setup_tools.install_command('codex')))
        self.assertEqual((options['env']['CODEX_NON_INTERACTIVE'], options['creationflags']), ('1', setup_tools.NO_WINDOW))
        self.assertEqual(options['stdin'], setup_tools.subprocess.DEVNULL)
        self.assertTrue((studio.root / 'setup' / 'codex.log').is_file())
        self.assertTrue(seen and all(.1 <= fraction <= .9 and message == 'Codex 설치 중…' for fraction, message in seen))
        stop.assert_called_once()

        cancel = threading.Event()
        cancel.set()
        with mock.patch.object(setup_tools.subprocess, 'Popen', return_value=Proc(polls=50)), \
                mock.patch.object(setup_tools, '_stop_tree') as stop, mock.patch.object(setup_tools.time, 'sleep'):
            with self.assertRaises(Invalid) as stopped:
                setup_tools._run_installer(studio, 'git', lambda fraction, message: None, cancel)
        self.assertEqual(str(stopped.exception), setup_tools.STOPPED)
        stop.assert_called_once()

    def test_a_program_that_asks_windows_says_so(self):
        studio = self.studio()
        seen = []
        with mock.patch.object(setup_tools.subprocess, 'Popen', return_value=Proc(polls=1)), \
                mock.patch.object(setup_tools, '_stop_tree'), mock.patch.object(setup_tools.time, 'sleep'), \
                mock.patch.object(setup_tools.shutil, 'which', return_value='C:/w/winget.exe'):
            setup_tools._run_installer(studio, 'obs', lambda fraction, message: seen.append(message), None)
        self.assertEqual(seen[0], 'OBS Studio 설치 중… Windows가 허용할지 물으면 [예]를 눌러 주세요.')

    def test_one_sign_in_window_per_ai(self):
        studio = self.studio()
        opened = []

        def popen(args, **options):
            opened.append((args, options))
            return Proc(polls=10 ** 6)
        with mock.patch.object(setup_tools.subprocess, 'Popen', side_effect=popen), \
                mock.patch.object(setup_tools.ai_router, 'claude_exe', return_value='C:/x/claude.exe'), \
                mock.patch.object(setup_tools.ai_router, 'agy_exe', return_value=None), \
                mock.patch.dict(setup_tools._LOGINS, {}, clear=True):
            self.assertEqual(setup_tools.login(studio, 'claude'), {'tool': 'claude', 'opened': True})
            self.assertEqual(setup_tools.login(studio, 'claude'), {'tool': 'claude', 'opened': False})
            with self.assertRaises(Invalid) as missing:
                setup_tools.login(studio, 'gemini')
        self.assertEqual(str(missing.exception), 'Antigravity CLI(agy)가 이 PC에 없어요. 먼저 설치해 주세요.')
        args, options = opened[0]
        self.assertEqual((len(opened), args), (1, setup_tools.login_command('claude', 'C:/x/claude.exe')))
        self.assertEqual((options['creationflags'], options['cwd']), (setup_tools.NEW_CONSOLE, str(studio.root / 'ai-choice')))
        # The subscription login only: a paid key in the environment never reaches the sign-in.
        self.assertNotIn('ANTHROPIC_API_KEY', {key.upper() for key in options['env']})


if __name__ == '__main__':
    unittest.main()
