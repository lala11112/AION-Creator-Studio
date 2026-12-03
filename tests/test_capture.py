import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio.capture import register_capture, submit_capture, submit_tests, unity_project_open, unity_root, wait_capture
from studio.store import Invalid, ProjectStore


class CaptureMailboxTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = Path(self.temp.name) / 'game'
        self.game.mkdir()
        self.output = Path(self.temp.name) / 'media' / 'shot.mp4'

    def request(self):
        return {'scene': 'Assets/Scenes/FirstDuel.unity', 'camera': 'game', 'seconds': 3, 'output': str(self.output)}

    def test_submit_writes_request(self):
        request_id = submit_capture(str(self.game), self.request())
        written = json.loads((self.game / 'AionCapture' / 'inbox' / f'{request_id}.json').read_text(encoding='utf-8'))
        self.assertEqual(written['id'], request_id)
        self.assertEqual((written['width'], written['height'], written['fps']), (1920, 1080, 60))
        self.assertEqual(written['camera'], 'game')
        self.assertTrue(written['createdAt'])

    def test_submit_tests_request(self):
        request_id = submit_tests(str(self.game))
        written = json.loads((self.game / 'AionCapture' / 'inbox' / f'{request_id}.json').read_text(encoding='utf-8'))
        self.assertEqual((written['id'], written['kind']), (request_id, 'tests'))

    def test_capture_demo_menu(self):
        request_id = submit_capture(str(self.game), {**self.request(), 'demoMenu': '하이작/첫 결투/자동 시연/회피 후 반격'})
        written = json.loads((self.game / 'AionCapture' / 'inbox' / f'{request_id}.json').read_text(encoding='utf-8'))
        self.assertEqual((written['kind'], written['demoMenu']), ('capture', '하이작/첫 결투/자동 시연/회피 후 반격'))
        plain = json.loads((self.game / 'AionCapture' / 'inbox' / f'{submit_capture(str(self.game), self.request())}.json')
                           .read_text(encoding='utf-8'))
        self.assertEqual(plain['demoMenu'], '')
        with self.assertRaises(Invalid):
            submit_capture(str(self.game), {**self.request(), 'demoMenu': 'File/Quit'})

    def test_capture_hide_ui(self):
        box = self.game / 'AionCapture' / 'inbox'
        read = lambda rid: json.loads((box / f'{rid}.json').read_text(encoding='utf-8'))
        self.assertIs(read(submit_capture(str(self.game), {**self.request(), 'hideUi': True}))['hideUi'], True)
        self.assertNotIn('hideUi', read(submit_capture(str(self.game), self.request())))

    def test_submit_rejects_bad_request(self):
        for change in ({'seconds': 0}, {'seconds': 31}, {'camera': 'drone'}, {'output': 'relative.mp4'}):
            with self.assertRaises(Invalid, msg=change):
                submit_capture(str(self.game), {**self.request(), **change})
        with self.assertRaises(Invalid):
            submit_capture(str(Path(self.temp.name) / 'missing'), self.request())

    def test_wait_reads_outbox(self):
        request_id = submit_capture(str(self.game), self.request())
        outbox = self.game / 'AionCapture' / 'outbox'

        def unity():
            time.sleep(.1)
            outbox.mkdir(parents=True, exist_ok=True)
            (outbox / f'{request_id}.json').write_text(json.dumps({'id': request_id, 'ok': True, 'output': str(self.output),
                                                                   'frames': 180, 'error': None}), encoding='utf-8')
        threading.Thread(target=unity).start()
        result = wait_capture(str(self.game), request_id, timeout=3, poll=.05)
        self.assertTrue(result['ok'])
        self.assertEqual(result['frames'], 180)

    def test_wait_timeout_moves_request(self):
        request_id = submit_capture(str(self.game), self.request())
        with self.assertRaises(Invalid) as caught:
            wait_capture(str(self.game), request_id, timeout=.2, poll=.05)
        self.assertIn('유니티가 응답하지 않아요', str(caught.exception))
        self.assertFalse((self.game / 'AionCapture' / 'inbox' / f'{request_id}.json').exists())
        self.assertTrue((self.game / 'AionCapture' / 'cancelled' / f'{request_id}.json').exists())

    def test_wait_timeout_marks_claimed_request_cancelled(self):
        # Review finding: once Unity moved the request to working/, a timeout left nothing for Unity to see.
        request_id = submit_capture(str(self.game), self.request())
        box = self.game / 'AionCapture'
        (box / 'working').mkdir(parents=True)
        (box / 'inbox' / f'{request_id}.json').replace(box / 'working' / f'{request_id}.json')
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(Invalid) as caught:
            wait_capture(str(self.game), request_id, timeout=1, cancel=cancel, poll=.05)
        self.assertIn('취소', str(caught.exception))
        marker = json.loads((box / 'cancelled' / f'{request_id}.json').read_text(encoding='utf-8'))
        self.assertEqual(marker['id'], request_id)
        self.assertTrue((box / 'working' / f'{request_id}.json').exists())

    def test_unity_root_finds_game_subfolder(self):
        self.assertEqual(unity_root(str(self.game)), self.game)
        (self.game / 'Game' / 'Assets').mkdir(parents=True)
        self.assertEqual(unity_root(str(self.game)), self.game / 'Game')
        (self.game / 'Assets').mkdir()
        self.assertEqual(unity_root(str(self.game)), self.game)

    def test_unity_project_open_needs_live_editor(self):
        root = self.game
        self.assertFalse(unity_project_open(root, pid_image=lambda pid: 'Unity.exe'))
        (root / 'Library').mkdir()
        (root / 'Library' / 'EditorInstance.json').write_text(json.dumps({'process_id': 4242}), encoding='utf-8')
        self.assertTrue(unity_project_open(root, pid_image=lambda pid: 'Unity.exe' if pid == 4242 else None))
        self.assertFalse(unity_project_open(root, pid_image=lambda pid: None))
        self.assertFalse(unity_project_open(root, pid_image=lambda pid: 'python.exe'))
        self.assertFalse(unity_project_open(root))  # real check: no process 4242 named Unity.exe here

    def test_mailbox_lives_in_unity_project(self):
        (self.game / 'Game' / 'Assets').mkdir(parents=True)
        request_id = submit_capture(str(self.game), self.request())
        self.assertTrue((self.game / 'Game' / 'AionCapture' / 'inbox' / f'{request_id}.json').exists())

    def test_failed_result_not_registered(self):
        store = ProjectStore(Path(self.temp.name) / 'data')
        project = store.create('편', 'script')
        with self.assertRaises(Invalid) as caught:
            register_capture(store, project['id'], {'id': 'x', 'ok': False, 'output': None, 'error': 'Recorder 실패'})
        self.assertIn('Recorder 실패', str(caught.exception))
        self.assertEqual(store.get(project['id'])['assets'], [])


if __name__ == '__main__':
    unittest.main()
