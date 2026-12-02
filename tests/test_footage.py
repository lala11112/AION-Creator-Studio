import copy
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio.footage import CAPTURE_SECONDS, FootageService, FootageTools, cut_plan
from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid, now

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


def cut(cid, source, camera=None):
    return {'id': cid, 'source': source, 'content': f'{cid} 화면', 'camera': camera, 'effects': []}


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class FootageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / 'game'
        self.game.mkdir()
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.settings.update(gameProjectPath=str(self.game), mediaRoot=str(self.root / 'media'))
        self.recording = self.root / 'obs.mp4'
        self.video(self.recording, 3)
        self.pid = self.studio.new_project('편', 'script')['id']
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '기둥', 'script': '[하이작]\n가',
                   'cuts': [cut('c1', 'dev'), cut('c2', 'demo', 'game'), cut('c3', 'camera', 'side')]},
                  {**copy.deepcopy(DEFAULT_SCENE), 'id': 's2', 'title': '시연', 'script': '[하이작]\n나',
                   'cuts': [cut('c4', 'manual'), cut('c5', 'screen'), cut('c6', 'concept')]}]
        production = {'scenes': {'s1': {'status': 'done', 'demoMenu': '하이작/첫 결투/자동 시연/회피 후 반격',
                                        'recording': {'path': str(self.recording)}}}}
        def setup(p):
            p.update(scenes=scenes, production=production)
            p['episode'] = {**p['episode'], 'confirmedAt': now()}
        self.studio.store.mutate(self.pid, setup)
        self.requests = []
        self.gate = None
        self.service = FootageService(self.studio, FootageTools(submit_capture=self.submit, wait=self.wait))

    def video(self, path, seconds):
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=320x180:rate=30:duration={seconds}',
                        '-pix_fmt', 'yuv420p', str(path)], check=True, capture_output=True)

    def submit(self, game, request):
        if self.gate:
            self.gate.wait(5)
        self.requests.append(request)
        self.video(Path(request['output']), 1)
        return f'cap-{len(self.requests)}'

    def wait(self, game, request_id, timeout=120, cancel=None, poll=.5):
        request = self.requests[int(request_id.split('-')[1]) - 1]
        return {'id': request_id, 'ok': True, 'output': request['output'], 'frames': 480, 'demoRan': True}

    def run_job(self, job):
        for _ in range(500):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], 'succeeded', state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def plan(self):
        return {c['cutId']: c for c in cut_plan(self.studio.store.get(self.pid))}

    def test_each_source_gets_its_kind_of_footage(self):
        plan = self.plan()
        self.assertEqual({k: v['kind'] for k, v in plan.items()},
                         {'c1': 'recording', 'c2': 'capture', 'c3': 'capture', 'c4': 'file', 'c5': 'file', 'c6': 'skip'})
        self.assertEqual(plan['c1']['footage']['path'], str(self.recording))  # the AI's OBS recording, used in place
        self.assertIsNone(plan['c2']['footage'])

    def test_capture_films_every_demo_and_camera_cut_with_the_scene_demo(self):
        self.run_job(self.service.capture(self.pid, {}))
        self.assertEqual(len(self.requests), 2)
        self.assertEqual({r['seconds'] for r in self.requests}, {CAPTURE_SECONDS})
        self.assertEqual({r['demoMenu'] for r in self.requests}, {'하이작/첫 결투/자동 시연/회피 후 반격'})
        self.assertEqual({r['camera'] for r in self.requests}, {'game'})
        plan = self.plan()
        self.assertEqual(plan['c2']['footage']['source'], 'capture')
        self.assertTrue(Path(plan['c3']['footage']['path']).is_file())
        with self.assertRaises(Invalid):
            self.service.capture(self.pid, {})  # nothing left to film: said plainly, nothing filmed twice
        self.assertEqual(len(self.requests), 2)

    def test_capture_waits_for_the_game(self):
        self.gate = threading.Event()
        job = self.service.capture(self.pid, {})
        with self.assertRaises(Invalid):
            self.service.capture(self.pid, {})
        with self.assertRaisesRegex(Invalid, '진행 중'):
            self.studio.build.start(self.pid, {})  # one job on the game at a time (not some other refusal)
        self.gate.set()
        self.run_job(job)

    def test_network_paths_are_refused_before_touching_them(self):
        # Review finding: a UNC path was opened (SMB login to another machine) before any check.
        import unittest.mock
        local_is_file = Path.is_file

        def guard(path):
            if str(path).startswith(('\\\\', '//')):
                raise AssertionError('touched the network path')
            return local_is_file(path)
        with unittest.mock.patch.object(Path, 'is_file', guard):
            for bad in (r'\\attacker\share\clip.mp4', '//attacker/share/clip.mp4'):
                with self.assertRaises(Invalid):
                    self.service.attach(self.pid, {'cutId': 'c4', 'path': bad})

    def test_attach_a_video_file_to_a_manual_cut(self):
        clip = self.root / '직접 시연.mp4'
        self.video(clip, 2)
        project = self.service.attach(self.pid, {'cutId': 'c4', 'path': str(clip)})
        self.assertAlmostEqual(project['footage']['cuts']['c4']['duration'], 2, delta=.1)
        self.assertEqual(self.plan()['c4']['footage']['source'], 'file')
        text = self.root / 'notes.txt'
        text.write_text('영상 아님', encoding='utf-8')
        for bad in ({'cutId': 'c4', 'path': str(self.root / 'missing.mp4')}, {'cutId': 'c4', 'path': str(text)},
                    {'cutId': 'nope', 'path': str(clip)}, {'cutId': 'c6', 'path': str(clip)}, {'cutId': 'c4', 'path': 'relative.mp4'},
                    {'cutId': 'c4', 'path': r'\\attacker\share\clip.mp4'}, {'cutId': 'c4', 'path': '//attacker/share/clip.mp4'}):
            with self.assertRaises(Invalid, msg=bad):
                self.service.attach(self.pid, bad)


if __name__ == '__main__':
    unittest.main()
