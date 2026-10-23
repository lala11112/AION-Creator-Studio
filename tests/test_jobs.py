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
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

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

    def test_interrupted_job_is_not_reported_successful_after_restart(self):
        atomic_json(self.root / 'jobs' / 'abc.json', {'id': 'abc', 'kind': 'render', 'status': 'running'})
        manager = JobManager(self.root)
        self.assertEqual(manager.get('abc')['status'], 'failed')
        self.assertIn('다시', manager.get('abc')['error'])
        manager.shutdown()

if __name__ == '__main__':
    unittest.main()
