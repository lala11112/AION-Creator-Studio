import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import launch
from studio import instance, pygame_game, pygame_runner, server

APP = Path(__file__).resolve().parents[1]
JUMP = Path(__file__).resolve().parent / 'fixtures' / 'pygame' / 'jump.py'


class FrozenRunnerTest(unittest.TestCase):
    def test_runner_command_when_frozen(self):
        with mock.patch.object(sys, 'frozen', True, create=True), \
                mock.patch.object(sys, 'executable', r'C:\Apps\AionBackend\AionBackend.exe'):
            command = pygame_game.runner_command(['check', '--game', 'g', '--seconds', '3'])
        self.assertEqual(command, [r'C:\Apps\AionBackend\AionBackend.exe', '--pyrunner', 'check', '--game', 'g', '--seconds', '3'])

    def test_runner_command_in_dev(self):
        self.assertFalse(getattr(sys, 'frozen', False))
        command = pygame_game.runner_command(['check', '--game', 'g'])
        self.assertEqual(command, [sys.executable, '-s', '-B', '-m', 'studio.pygame_runner', 'check', '--game', 'g'])

    def test_launch_pyrunner_skips_lock_and_server(self):
        received = []

        def refuse(*args, **kwargs):
            raise AssertionError('the runner path must not lock the data folder or start a server')

        def run_game(argv):
            received.append(argv)
            return 7

        argv = ['launch.py', '--pyrunner', 'check', '--game', 'g', '--seconds', '3']
        with mock.patch.object(sys, 'argv', argv), mock.patch.object(instance, 'InstanceLock', refuse), \
                mock.patch.object(server, 'make_server', refuse), mock.patch.object(server, 'Studio', refuse), \
                mock.patch.object(pygame_runner, 'main', run_game):
            self.assertEqual(launch.main(), 7)
        self.assertEqual(received, [['check', '--game', 'g', '--seconds', '3']])

    def test_launch_pyrunner_loads_no_more_than_the_dev_runner(self):
        # The guard lets a game import whatever is already loaded, so the packaged path (launch.py --pyrunner) may load
        # nothing the dev path (-m studio.pygame_runner) does not. Both run the same game; -X importtime lists every
        # module each one imports. (The runner's environment also has no home folder, which studio.subscriptions needs.)
        game = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, game, True)
        shutil.copyfile(JUMP, game / 'game.py')

        def imported(entry):
            args = ['check', '--game', str(game),'--font', str(pygame_game.FONT), '--seconds', '1']
            done = subprocess.run([sys.executable, '-s', '-B', '-X', 'importtime', *entry, *args], cwd=str(APP),
                                  env=pygame_game._environment(True), capture_output=True, text=True, encoding='utf-8',
                                  errors='replace', timeout=60, creationflags=pygame_game.NO_WINDOW)
            self.assertTrue(json.loads(done.stdout.strip().splitlines()[-1])['ok'], done.stderr[-2000:])
            return {line.split('|')[-1].strip() for line in done.stderr.splitlines() if line.startswith('import time:')}

        extra = imported(['launch.py', '--pyrunner']) - imported(['-m', 'studio.pygame_runner'])
        # studio.pygame_runner: the same module; the dev path runs it as __main__ instead of importing it by name.
        self.assertEqual(extra - {'studio.pygame_runner'}, set())

    def test_build_script_keeps_the_runner_flags(self):
        # Without pygame the packaged runner cannot start; without hash_seed=0 (PyInstaller ignores PYTHONHASHSEED) the
        # packaged form films a different video for the same game and scene.
        lines = (APP / 'build-desktop.ps1').read_text(encoding='utf-8').splitlines()
        index = next(i for i, line in enumerate(lines) if '-m PyInstaller' in line)
        build = lines[index].split()
        for name in ('pygame', 'studio.pygame_runner', 'studio.pygame_safety', 'math', 'random', 'collections', 'itertools',
                     'functools', 'heapq', 'bisect', 'colorsys'):
            self.assertIn(name, [build[i + 1] for i, word in enumerate(build) if word == '--hidden-import'])
        self.assertIn(['--python-option', 'hash_seed=0'], [build[i:i + 2] for i in range(len(build))])
        self.assertTrue(lines[index - 1].strip().startswith('#'), 'the build line needs its comment')

    def test_requirements_pin_pygame(self):
        for name in ('requirements.txt', 'requirements-desktop-build.txt'):
            lines = [line.strip() for line in (APP / name).read_text(encoding='utf-8').splitlines()]
            self.assertEqual([line for line in lines if 'pygame' in line and not line.startswith('#')], ['pygame-ce==2.5.8'], name)


if __name__ == '__main__':
    unittest.main()
