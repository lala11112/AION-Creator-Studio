import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import launch
from studio import instance, pygame_game, pygame_runner, server

APP = Path(__file__).resolve().parents[1]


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

    def test_launch_pyrunner_loads_no_server_module(self):
        # The runner's environment has no home folder (studio.subscriptions needs one at import), and its guard lets a
        # game import whatever is already loaded: the runner path must not import the server's modules.
        probe = ('import sys, launch\nfrom studio import pygame_runner\npygame_runner.main = lambda argv: 0\n'
                 'sys.argv = ["launch.py", "--pyrunner", "check"]\nlaunch.main()\n'
                 'print(sorted(m for m in sys.modules if m.startswith("studio.")\n'
                 '             and m not in ("studio.pygame_runner", "studio.pygame_safety")))')
        done = subprocess.run([sys.executable, '-s', '-B', '-c', probe], cwd=str(APP), env=pygame_game._environment(True),
                              capture_output=True, text=True, timeout=60, creationflags=pygame_game.NO_WINDOW)
        self.assertEqual(done.stdout.strip().splitlines()[-1:], ['[]'], done.stderr)

    def test_requirements_pin_pygame(self):
        for name in ('requirements.txt', 'requirements-desktop-build.txt'):
            lines = [line.strip() for line in (APP / name).read_text(encoding='utf-8').splitlines()]
            self.assertEqual([line for line in lines if 'pygame' in line and not line.startswith('#')], ['pygame-ce==2.5.8'], name)


if __name__ == '__main__':
    unittest.main()
