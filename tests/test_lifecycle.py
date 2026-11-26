import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]


class WatchStdinTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt' and shutil.which('git'), 'Git for Windows only')
    def test_children_do_not_inherit_the_watched_pipe(self):
        # In the desktop app every topic request froze: Git for Windows hangs at startup on an inherited pipe that
        # another thread is reading, and the engine reads the series context with git before starting the job.
        child = textwrap.dedent('''
            import subprocess, time
            from studio.lifecycle import watch_stdin
            watch_stdin(lambda: None)
            time.sleep(.3)
            done = subprocess.run(['git', '--version'], capture_output=True, timeout=20)
            print('git ok' if done.returncode == 0 else 'git failed', flush=True)
        ''')
        with tempfile.TemporaryFile() as out:
            # The pipe stays open (no communicate) so the watcher's read is still pending when git starts.
            proc = subprocess.Popen([sys.executable, '-c', child], cwd=APP, stdin=subprocess.PIPE, stdout=out, stderr=out)
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True)
                proc.wait()
                self.fail('git hung behind the watched stdin pipe')
            finally:
                proc.stdin.close()
            out.seek(0)
            self.assertIn(b'git ok', out.read())

    def test_closing_the_pipe_still_calls_back(self):
        child = textwrap.dedent('''
            import threading
            from studio.lifecycle import watch_stdin
            closed = threading.Event()
            watch_stdin(closed.set)
            print('closed' if closed.wait(10) else 'not closed', flush=True)
        ''')
        proc = subprocess.Popen([sys.executable, '-c', child], cwd=APP, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        out, _ = proc.communicate(timeout=15)  # closes our end of the pipe
        self.assertIn(b'closed', out)


if __name__ == '__main__':
    unittest.main()
