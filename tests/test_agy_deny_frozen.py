import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import launch
from studio import instance

APP = Path(__file__).resolve().parents[1]


class FrozenDenyHookTest(unittest.TestCase):
    def test_launch_agy_deny_refuses_and_starts_nothing(self):
        for stdin in ('{"toolCall": {"name": "run_command"}}', ''):
            with self.subTest(stdin=stdin):
                done = subprocess.run([sys.executable, '-B', 'launch.py', '--agy-deny'], cwd=str(APP), input=stdin,
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(done.stdout)['decision'], 'deny')
                self.assertNotIn('usage:', done.stderr)

    def test_launch_agy_deny_skips_lock(self):
        def refuse(*args, **kwargs):
            raise AssertionError('the deny hook must not lock the data folder')

        out = io.StringIO()
        with mock.patch.object(sys, 'argv', ['launch.py', '--agy-deny']), mock.patch.object(instance, 'InstanceLock', refuse), \
                mock.patch.object(sys, 'stdin', io.StringIO('{"toolCall": {"name": "run_command"}}')), redirect_stdout(out):
            self.assertEqual(launch.main(), 0)
        self.assertEqual(json.loads(out.getvalue())['decision'], 'deny')


if __name__ == '__main__':
    unittest.main()
