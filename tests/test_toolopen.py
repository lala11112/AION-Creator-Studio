import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from studio import toolopen
from studio.store import Invalid

VERSION = '6000.3.22f1'


class Proc:
    """A stand-in for a started program: never a real Unity or OBS in tests."""

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


class Starter:
    def __init__(self):
        self.calls, self.procs = [], []

    def __call__(self, args, cwd=None):
        self.calls.append((list(args), cwd))
        self.procs.append(Proc())
        return self.procs[-1]


class FindingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = {'ProgramFiles': str(self.root / 'pf'), 'APPDATA': str(self.root / 'appdata')}
        (self.root / 'appdata' / 'UnityHub').mkdir(parents=True)

    def hub(self, name, value):
        (self.root / 'appdata' / 'UnityHub' / name).write_text(value if isinstance(value, str) else json.dumps(value),
                                                                encoding='utf-8')

    def test_unity_version_reads_the_editor_version(self):
        settings = self.root / 'ProjectSettings'
        self.assertEqual(toolopen.unity_version(self.root), '')
        settings.mkdir()
        (settings / 'ProjectVersion.txt').write_text(
            f'm_EditorVersion: {VERSION}\nm_EditorVersionWithRevision: {VERSION} (1c726e1fb402)\n', encoding='utf-8')
        self.assertEqual(toolopen.unity_version(self.root), VERSION)

    def test_unity_editor_prefers_the_default_hub_folder(self):
        default = Path(self.env['ProgramFiles']) / 'Unity' / 'Hub' / 'Editor' / VERSION / 'Editor' / 'Unity.exe'
        self.hub('secondaryInstallPath.json', json.dumps(str(self.root / 'D')))
        found = toolopen.unity_editor(VERSION, env=self.env, exists=lambda p: True)
        self.assertEqual(found, default)

    def test_unity_editor_falls_back_to_the_secondary_folder(self):
        self.hub('secondaryInstallPath.json', json.dumps(str(self.root / 'D')))
        secondary = self.root / 'D' / VERSION / 'Editor' / 'Unity.exe'
        found = toolopen.unity_editor(VERSION, env=self.env, exists=lambda p: Path(p) == secondary)
        self.assertEqual(found, secondary)

    def test_unity_editor_reads_located_editors(self):
        self.hub('secondaryInstallPath.json', '""')
        located = self.root / 'E' / 'Unity.exe'
        self.hub('editors-v2.json', {'schema_version': '2', 'data': [
            {'version': '2022.3.1f1', 'location': [str(self.root / 'old.exe')]},
            {'version': VERSION, 'location': [located.as_posix()], 'manual': True}]})
        found = toolopen.unity_editor(VERSION, env=self.env, exists=lambda p: Path(p) == located)
        self.assertEqual(found, located)

    def test_unity_editor_survives_broken_hub_files(self):
        self.hub('secondaryInstallPath.json', '{broken')
        self.hub('editors-v2.json', '[1, 2')
        self.assertIsNone(toolopen.unity_editor(VERSION, env=self.env, exists=lambda p: False))
        self.hub('editors-v2.json', {'data': [None, {'version': VERSION, 'location': 'not a list'}]})
        self.assertIsNone(toolopen.unity_editor(VERSION, env=self.env, exists=lambda p: False))
        self.assertIsNone(toolopen.unity_editor(VERSION, env={}, exists=lambda p: False))

    def test_unity_editor_none_when_version_is_empty(self):
        self.assertIsNone(toolopen.unity_editor('', env=self.env, exists=lambda p: True))

    def test_obs_exe_uses_the_registry_folder_then_program_files(self):
        installed = self.root / 'obs' / 'bin' / '64bit' / 'obs64.exe'
        default = Path(self.env['ProgramFiles']) / 'obs-studio' / 'bin' / '64bit' / 'obs64.exe'
        self.assertEqual(toolopen.obs_exe(lambda: str(self.root / 'obs'), env=self.env, exists=lambda p: True), installed)
        self.assertEqual(toolopen.obs_exe(lambda: str(self.root / 'obs'), env=self.env, exists=lambda p: Path(p) == default),
                         default)
        self.assertEqual(toolopen.obs_exe(lambda: None, env=self.env, exists=lambda p: True), default)

    def test_obs_exe_none_when_nothing_exists(self):
        self.assertIsNone(toolopen.obs_exe(lambda: str(self.root / 'obs'), env=self.env, exists=lambda p: False))
        self.assertIsNone(toolopen.obs_exe(lambda: None, env={}, exists=lambda p: True))

    def test_reveal_command_quotes_the_path(self):
        self.assertEqual(toolopen.reveal_command(Path(r'C:\a b\c.mp4')), r'explorer /select,"C:\a b\c.mp4"')

    def test_reveal_file_uses_the_given_opener(self):
        calls = []
        toolopen.reveal_file(Path(r'C:\a b\c.mp4'), calls.append)
        self.assertEqual(calls, [Path(r'C:\a b\c.mp4')])


class LauncherTest(unittest.TestCase):
    """The engine never becomes the tool's parent: a short launcher starts it and exits (final review, 12/7)."""

    def runner(self, returncode=0, stdout=b'4321\r\n', stderr=b''):
        calls = []

        def run(command, cwd=None):
            calls.append((command, cwd))
            return subprocess.CompletedProcess(command, returncode, stdout, stderr)
        return run, calls

    def test_launcher_command_from_source_and_packaged(self):
        args = [r'C:\Program Files\Unity\Editor\Unity.exe', '-projectPath', r'D:\내 게임\Game']
        with mock.patch.object(sys, 'frozen', False, create=True):
            self.assertEqual(toolopen.launcher_command(args, r'C:\a b'),
                             [sys.executable, '-s', '-B', '-m', 'studio.toolstart', r'C:\a b', *args])
        with mock.patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(toolopen.launcher_command(args), [sys.executable, '--start-tool', '', *args])

    def test_start_detached_runs_the_launcher_and_reads_the_id(self):
        run, calls = self.runner()
        exe = Path(r'C:\Program Files\obs-studio\bin\64bit\obs64.exe')
        with mock.patch.object(sys, 'frozen', False, create=True):
            started = toolopen.start_detached([exe, '--arg with space'], cwd=str(exe.parent), run=run, lookup=lambda pid: None)
        command, folder = calls[0]
        self.assertEqual(command, toolopen.launcher_command([str(exe), '--arg with space'], str(exe.parent)))
        self.assertEqual(command[-3:], [str(exe.parent), str(exe), '--arg with space'])   # the tool's own folder, untouched
        self.assertEqual(started.pid, 4321)
        # From source, `-m studio.toolstart` must find the studio package: the launcher itself runs in the app folder
        # (the unpackaged desktop app starts the engine in .venv\Scripts).
        app = Path(toolopen.__file__).resolve().parents[1]
        self.assertTrue((app / 'studio' / 'toolstart.py').is_file())
        self.assertEqual(folder, str(app))
        with mock.patch.object(sys, 'frozen', True, create=True):
            toolopen.start_detached([exe], run=run, lookup=lambda pid: None)
        self.assertIsNone(calls[1][1])          # the packaged launcher is the exe itself: any folder works

    def test_start_detached_fails_as_oserror(self):
        for returncode, stdout in ((1, b''), (0, b''), (0, b'not a number\n'), (0, b'0\n')):
            with self.subTest(returncode=returncode, stdout=stdout):
                run, _ = self.runner(returncode, stdout, b'[WinError 2] The system cannot find the file specified')
                with self.assertRaises(OSError):
                    toolopen.start_detached(['C:/nothing.exe'], run=run)

        def slow(command, cwd=None):
            raise subprocess.TimeoutExpired(command, toolopen.LAUNCH_TIMEOUT)
        with self.assertRaises(OSError):
            toolopen.start_detached(['C:/nothing.exe'], run=slow)

    def test_poll_follows_the_image_of_the_id(self):
        run, _ = self.runner()
        images = {4321: 'Unity.exe'}
        started = toolopen.start_detached([r'C:\Unity\Editor\Unity.exe'], run=run, lookup=images.get)
        self.assertIsNone(started.poll())
        images[4321] = 'notepad.exe'            # the id went to another program
        self.assertIsNotNone(started.poll())
        del images[4321]                        # the editor ended
        self.assertIsNotNone(started.poll())

    def test_the_tool_outlives_a_quick_launcher(self):
        # The only real program here is this interpreter: the launcher, and a target that sleeps 4 s and ends by itself.
        launchers = []

        def run(command, cwd=None):
            process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, creationflags=toolopen.NO_WINDOW)
            launchers.append(process.pid)
            out, err = process.communicate(timeout=toolopen.LAUNCH_TIMEOUT)
            return subprocess.CompletedProcess(command, process.returncode, out, err)

        # Run from a folder without the studio package, as the unpackaged desktop engine does (.venv\Scripts).
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(elsewhere.name)
        began = time.monotonic()
        started = toolopen.start_detached([sys.executable, '-c', 'import time; time.sleep(4)'], run=run)
        self.assertLess(time.monotonic() - began, 3)            # the target did not keep the launcher's pipe open
        self.assertNotIn(started.pid, (os.getpid(), *launchers))
        self.assertIsNone(started.poll())                        # alive, and still the interpreter it started

    def test_start_tool_main_prints_the_id(self):
        from studio import toolstart
        printed = []
        with mock.patch.object(toolstart, 'start', lambda cwd, args: SimpleNamespace(pid=77)) as _, \
                mock.patch('builtins.print', lambda *a, **k: printed.append(a)):
            self.assertEqual(toolstart.main(['', 'C:/x.exe', '-a']), 0)
        self.assertEqual(printed, [(77,)])
        self.assertEqual(toolstart.main([]), 2)

        def broken(cwd, args):
            raise OSError('[WinError 2] nope')
        with mock.patch.object(toolstart, 'start', broken), mock.patch('sys.stderr'):
            self.assertEqual(toolstart.main(['', 'C:/x.exe']), 1)

    def test_start_tool_breaks_away_from_the_engine_job(self):
        # The desktop engine runs in a kill-on-close job (lifecycle.py): a tool left in it dies when the app closes.
        from studio import lifecycle, toolstart
        self.assertTrue(lifecycle.JOB_LIMITS & lifecycle.BREAKAWAY_OK)
        self.assertTrue(lifecycle.JOB_LIMITS & lifecycle.KILL_ON_JOB_CLOSE)
        flags = []

        def popen(args, creationflags=0, **options):
            flags.append(creationflags)
            if creationflags & toolstart.BREAKAWAY:
                raise PermissionError(5, 'Access is denied')      # a job that does not allow breaking away
            self.assertEqual((options['stdin'], options['stdout'], options['stderr']), (subprocess.DEVNULL,) * 3)
            self.assertTrue(options['close_fds'])
            return SimpleNamespace(pid=9)
        with mock.patch.object(toolstart.subprocess, 'Popen', popen):
            self.assertEqual(toolstart.start('', ['C:/x.exe']).pid, 9)
        self.assertEqual(flags, [toolstart.DETACHED | toolstart.BREAKAWAY, toolstart.DETACHED])

    def test_launch_hands_start_tool_over_before_the_heavy_imports(self):
        import launch
        from studio import toolstart
        seen = []
        blocked = {name: None for name in ('studio.instance', 'studio.server', 'argparse')}
        with mock.patch.object(sys, 'argv', ['AionBackend.exe', '--start-tool', '', 'C:/x.exe', '-a']), \
                mock.patch.object(toolstart, 'main', lambda argv: seen.append(argv) or 0), \
                mock.patch.dict(sys.modules, blocked):
            self.assertEqual(launch.main(), 0)
        self.assertEqual(seen, [['', 'C:/x.exe', '-a']])


class ToolOpenerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = Path(self.temp.name) / 'game'
        (self.game / 'Assets').mkdir(parents=True)
        (self.game / 'ProjectSettings').mkdir()
        (self.game / 'ProjectSettings' / 'ProjectVersion.txt').write_text(f'm_EditorVersion: {VERSION}\n', encoding='utf-8')
        self.settings = {'gameProjectPath': str(self.game)}
        projects = {'p1': {'id': 'p1'}}

        def get(project_id):
            if project_id not in projects:
                raise Invalid('프로젝트를 찾을 수 없습니다.')
            return projects[project_id]

        studio = SimpleNamespace(store=SimpleNamespace(get=get),
                                 series_setting=lambda project, key: self.settings.get(key) or '')
        self.opener = toolopen.ToolOpener(studio)
        self.starter = Starter()
        self.editor = Path(self.temp.name) / 'Unity' / 'Unity.exe'
        self.obs = Path(self.temp.name) / 'obs' / 'bin' / '64bit' / 'obs64.exe'
        self.state = {'open': False, 'obs': False, 'editor': self.editor, 'exe': self.obs}
        for name, value in (('unity_project_open', lambda root: self.state['open']),
                            ('process_running', lambda name: self.state['obs'] and name == 'obs64.exe'),
                            ('unity_editor', lambda version: self.state['editor'] if version == VERSION else None),
                            ('obs_exe', lambda: self.state['exe'])):
            patcher = mock.patch.object(toolopen, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def refused(self, tool, code):
        with self.assertRaises(toolopen.ToolClosed) as caught:
            self.opener.open('p1', tool, self.starter)
        self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.starter.calls, [])
        return str(caught.exception)

    def test_open_unity_starts_the_editor_with_the_project(self):
        self.assertEqual(self.opener.open('p1', 'unity', self.starter), {'tool': 'unity', 'state': 'starting'})
        self.assertEqual(self.starter.calls, [([str(self.editor), '-projectPath', str(self.game)], None)])

    def test_open_unity_does_not_start_twice_while_the_first_is_alive(self):
        self.opener.open('p1', 'unity', self.starter)
        self.assertEqual(self.opener.open('p1', 'unity', self.starter), {'tool': 'unity', 'state': 'starting'})
        self.assertEqual(len(self.starter.calls), 1)
        self.starter.procs[0].code = 0          # the first editor went away before it opened the project
        self.assertEqual(self.opener.open('p1', 'unity', self.starter), {'tool': 'unity', 'state': 'starting'})
        self.assertEqual(len(self.starter.calls), 2)

    def test_open_unity_remembers_each_game_folder(self):
        # Series A's editor can run for hours: a press for series B's game must still start B's editor.
        other = Path(self.temp.name) / 'other'
        (other / 'Assets').mkdir(parents=True)
        (other / 'ProjectSettings').mkdir()
        (other / 'ProjectSettings' / 'ProjectVersion.txt').write_text(f'm_EditorVersion: {VERSION}\n', encoding='utf-8')
        self.opener.open('p1', 'unity', self.starter)
        self.settings['gameProjectPath'] = str(other)
        self.assertEqual(self.opener.open('p1', 'unity', self.starter), {'tool': 'unity', 'state': 'starting'})
        self.assertEqual([call[0][2] for call in self.starter.calls], [str(self.game), str(other)])
        self.opener.open('p1', 'unity', self.starter)                   # B still loading
        self.settings['gameProjectPath'] = str(self.game)
        self.opener.open('p1', 'unity', self.starter)                   # A still loading
        self.assertEqual(len(self.starter.calls), 2)

    def test_open_unity_says_running_when_the_project_is_open(self):
        self.state['open'] = True
        self.assertEqual(self.opener.open('p1', 'unity', self.starter), {'tool': 'unity', 'state': 'running'})
        self.assertEqual(self.starter.calls, [])

    def test_open_unity_finds_the_game_subfolder(self):
        (self.game / 'Assets').rmdir()
        (self.game / 'Game' / 'Assets').mkdir(parents=True)
        (self.game / 'Game' / 'ProjectSettings').mkdir()
        (self.game / 'Game' / 'ProjectSettings' / 'ProjectVersion.txt').write_text(f'm_EditorVersion: {VERSION}\n',
                                                                                     encoding='utf-8')
        self.opener.open('p1', 'unity', self.starter)
        self.assertEqual(self.starter.calls[0][0][2], str(self.game / 'Game'))

    def test_open_unity_refuses_without_a_game_folder(self):
        self.settings['gameProjectPath'] = ''
        self.assertEqual(self.refused('unity', 'no_game'), '시리즈 설정에서 게임 프로젝트 폴더를 지정해 주세요.')
        self.settings['gameProjectPath'] = str(self.game / 'gone')
        self.refused('unity', 'no_game')

    def test_open_unity_refuses_when_no_editor_is_found(self):
        self.state['editor'] = None
        self.assertEqual(self.refused('unity', 'editor_missing'),
                         f'이 PC에서 유니티 {VERSION}을 찾지 못했어요. 유니티 허브에서 프로젝트를 열어 주세요.')
        (self.game / 'ProjectSettings' / 'ProjectVersion.txt').unlink()
        self.assertEqual(self.refused('unity', 'editor_missing'),
                         '게임 프로젝트의 유니티 버전을 읽지 못했어요. 유니티 허브에서 프로젝트를 열어 주세요.')

    def test_open_obs_starts_in_its_own_folder(self):
        self.assertEqual(self.opener.open('p1', 'obs', self.starter), {'tool': 'obs', 'state': 'starting'})
        self.assertEqual(self.starter.calls, [([str(self.obs)], str(self.obs.parent))])
        self.opener.open('p1', 'obs', self.starter)                     # still starting: not a second OBS
        self.assertEqual(len(self.starter.calls), 1)

    def test_open_obs_running(self):
        self.state['obs'] = True
        self.assertEqual(self.opener.open('p1', 'obs', self.starter), {'tool': 'obs', 'state': 'running'})
        self.assertEqual(self.starter.calls, [])

    def test_open_obs_missing(self):
        self.state['exe'] = None
        self.assertEqual(self.refused('obs', 'obs_missing'), '이 PC에서 OBS를 찾지 못했어요. OBS를 직접 켜 주세요.')

    def test_open_refuses_an_unknown_tool(self):
        for tool in ('notepad', '', None, ['unity'], 'C:/x.exe'):
            with self.subTest(tool):
                self.assertEqual(self.refused(tool, 'tool_unknown'), '열 수 없는 프로그램이에요.')

    def test_tool_closed_is_a_refusal_with_a_code(self):
        closed = toolopen.ToolClosed('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed')
        self.assertIsInstance(closed, Invalid)
        self.assertEqual((str(closed), closed.code), ('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed'))


if __name__ == '__main__':
    unittest.main()
