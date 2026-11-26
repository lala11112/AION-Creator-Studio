import tempfile
import threading
import time
import unittest
from pathlib import Path
from studio.jobs import JobManager
from studio.store import atomic_json


class JobTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime')
        # A cleanup (not tearDown), registered first so it runs last: worker threads a test leaves behind are
        # stopped by its own cleanups before the folder goes (they used to recreate it after a failed assertion).
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_long_waits_never_hold_back_a_render(self):
        # Performance review: two workers for everything, so a fal poll and an upload left renders 'queued' for hours.
        manager = JobManager(self.root)
        gate = threading.Event()
        self.addCleanup(manager.shutdown)
        self.addCleanup(gate.set)  # runs before shutdown
        for kind, resource in (('video-generate', 'r1'), ('upload', 'r2'), ('production-start', 'game')):
            manager.submit(kind, lambda progress, cancel: gate.wait(5), 'p1', resource)
        render = manager.submit('episode-render', lambda progress, cancel: 'mp4', 'p1', None)
        for _ in range(100):
            if manager.get(render['id'])['status'] == 'succeeded':
                break
            time.sleep(.02)
        self.assertEqual(manager.get(render['id'])['status'], 'succeeded')

    def test_an_exclusive_job_refuses_any_other_kind_on_its_resource(self):
        from studio.store import Invalid
        manager = JobManager(self.root)
        gate = threading.Event()
        self.addCleanup(manager.shutdown)
        self.addCleanup(gate.set)
        manager.submit('voice-tts', lambda progress, cancel: gate.wait(5), 'p1', 'voice', exclusive=True)
        with self.assertRaises(Invalid):
            manager.submit('voice-tts-fetch', lambda progress, cancel: None, 'p1', 'voice', exclusive=True)
        manager.submit('voice-tts-fetch', lambda progress, cancel: None, 'p2', 'voice', exclusive=True)  # another project

    def test_cancel_stops_owned_job_and_failure_is_visible(self):
        manager = JobManager(self.root)
        started = threading.Event()
        def run(progress, cancel):
            started.set()
            cancel.wait(2)
            if cancel.is_set():
                raise RuntimeError('cancelled')
        job = manager.submit('render', run)
        self.assertTrue(started.wait(2))
        manager.cancel(job['id'])
        manager.shutdown()
        self.assertEqual(manager.get(job['id'])['status'], 'cancelled')

    def test_app_shutdown_is_marked_closing_and_user_cancel_is_not(self):
        manager = JobManager(self.root)
        seen = []
        started = threading.Event()
        def run(progress, cancel):
            started.set()
            cancel.wait(2)
            seen.append(getattr(cancel, 'closing', None))
            raise RuntimeError('stopped')
        manager.submit('render', run)
        self.assertTrue(started.wait(2))
        manager.shutdown()
        self.assertEqual(seen, [True])

        manager = JobManager(self.root)
        started = threading.Event()
        job = manager.submit('render', run)
        self.assertTrue(started.wait(2))
        manager.cancel(job['id'])
        manager.shutdown()
        self.assertEqual(seen, [True, False])

    def test_active_job_lookup_covers_every_kind_for_one_resource(self):
        manager = JobManager(self.root)
        gate = threading.Event()
        def run(progress, cancel):
            gate.wait(2)
        job = manager.submit('video-generate', run, 'p1', 'r1')
        self.assertEqual(manager.active_for('p1', 'r1')['id'], job['id'])
        self.assertIsNone(manager.active_for('p1', 'other'))
        gate.set()
        manager.shutdown()

    def test_interrupted_job_is_not_reported_successful_after_restart(self):
        atomic_json(self.root / 'jobs' / 'abc.json', {'id': 'abc', 'kind': 'render', 'status': 'running'})
        manager = JobManager(self.root)
        self.assertEqual(manager.get('abc')['status'], 'failed')
        self.assertIn('다시', manager.get('abc')['error'])
        manager.shutdown()

if __name__ == '__main__':
    unittest.main()
