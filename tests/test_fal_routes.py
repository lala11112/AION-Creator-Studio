import base64
import http.client
import io
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from PIL import Image

from studio.fal import FalVideoService, estimate_usd
from studio.server import Studio, make_server

KEY = 'key_routeTest0123456789abcdefgh9876'
# The route checks the client's estimate against today's price; pricing itself is pinned in test_fal.py.
PRICE = estimate_usd('fast', '768P', 5)
SUBMIT = {'request_id': 'r-route', 'status_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/r-route/status',
          'response_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/r-route',
          'cancel_url': 'https://queue.fal.run/minimax/h3-max-turbo/requests/r-route/cancel', 'queue_position': 0}


class FakeAI:
    provider = 'codex'
    config = {}

    def status(self):
        return {'provider': 'codex', 'available': True, 'capabilities': {'planning': True, 'image': False, 'highlights': True}, 'message': 'test'}


class FakeMedia:
    ffmpeg = __file__
    config = {}

    def probe(self, path):
        return {'duration': 5, 'width': 1280, 'height': 720, 'audioStreams': [], 'videoCodec': 'h264', 'frameRate': 30}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test'}


class FalFake:
    def __init__(self):
        self.methods = []

    def __call__(self, method, url, headers, data):
        self.methods.append(method)
        if method == 'POST':
            return 200, json.dumps(SUBMIT).encode()
        if url.endswith('/status'):
            return 200, b'{"status":"COMPLETED"}'
        return 200, json.dumps({'video': {'url': 'https://v3.fal.media/files/route.mp4'}}).encode()


class FalRouteTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch('studio.secret_store.protect', side_effect=lambda b, *a: b),
                        patch('studio.secret_store.unprotect', side_effect=lambda b: b)]
        for p in self.patches:
            p.start()
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime')
        self.studio = Studio(Path(self.temp.name), ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.fake = FalFake()
        self.studio.fal = FalVideoService(self.studio.root, transport=self.fake,
                                          download=lambda url, dest: Path(dest).write_bytes(b'mp4'), poll_seconds=0)
        self.server = make_server(self.studio, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.cookie = ''
        self.login()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.studio.jobs.shutdown()
        self.temp.cleanup()
        for p in self.patches:
            p.stop()

    def request(self, method, path, value=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        headers = {'Cookie': self.cookie}
        raw = None
        if value is not None:
            raw = json.dumps(value).encode()
            headers['Content-Type'] = 'application/json'
        conn.request(method, path, body=raw, headers=headers)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def login(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('GET', '/?token=' + self.server.launch_token)
        response = conn.getresponse()
        response.read()
        self.cookie = response.getheader('Set-Cookie').split(';')[0]
        conn.close()

    def wait_job(self, job_id):
        for _ in range(300):
            status, data = self.request('GET', '/api/jobs/' + job_id)
            job = json.loads(data)
            if job['status'] in ('succeeded', 'failed', 'cancelled'):
                return job
            time.sleep(0.05)
        self.fail('job did not finish')

    def png(self):
        buffer = io.BytesIO()
        Image.new('RGB', (640, 360), (40, 80, 120)).save(buffer, 'PNG')
        return buffer.getvalue()

    def test_key_is_never_echoed_by_any_route(self):
        status, body = self.request('PUT', '/api/fal/key', {'key': KEY})
        self.assertEqual(status, 200)
        self.assertNotIn(KEY.encode(), body)
        self.assertEqual(json.loads(body)['last4'], KEY[-4:])
        status, body = self.request('GET', '/api/bootstrap')
        self.assertEqual(status, 200)
        self.assertNotIn(KEY.encode(), body)
        self.assertTrue(json.loads(body)['fal']['connected'])
        status, body = self.request('GET', '/api/fal')
        self.assertNotIn(KEY.encode(), body)
        self.assertEqual(status, 200)

    def test_generation_route_checks_price_then_runs_one_job_to_an_asset(self):
        self.request('PUT', '/api/fal/key', {'key': KEY})
        project = json.loads(self.request('POST', '/api/projects', {'title': 'route', 'mode': 'script'})[1])
        pid = project['id']
        board = Path(self.temp.name) / 'board.png'
        board.write_bytes(self.png())
        asset, _ = self.studio.store.import_asset(pid, board)
        scene = {'id': 'sc1', 'title': '장면', 'script': '대본', 'duration': 5, 'included': True,
                 'imageAssetId': asset['id'], 'storyboards': [], 'captions': []}
        self.studio.store.mutate(pid, lambda p: p.update(scenes=[scene]))
        body = {'model': 'fast', 'resolution': '768P', 'durationSec': 5, 'prompt': '문을 연다',
                'estimatedUsd': 0.08, 'sceneId': 'sc1', 'imageAssetId': asset['id'], 'boardId': None, 'requestKey': 'route-first-0001'}
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations', body)
        self.assertEqual(status, 400)
        self.assertIn('금액이 바뀌었어요', json.loads(data)['error'])
        self.assertEqual(self.studio.store.get(pid).get('aiVideoGenerations', []), [])
        self.assertEqual(self.fake.methods, [])

        body['estimatedUsd'] = PRICE
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations', body)
        self.assertEqual(status, 202)
        started = json.loads(data)
        job = self.wait_job(started['job']['id'])
        self.assertEqual(job['status'], 'succeeded', job.get('error'))
        self.assertEqual(self.fake.methods.count('POST'), 1)
        current = json.loads(self.request('GET', f'/api/projects/{pid}')[1])
        record = current['aiVideoGenerations'][0]
        self.assertEqual(record['state'], 'completed')
        ai_asset = next(a for a in current['assets'] if a['id'] == record['assetId'])
        self.assertEqual(ai_asset['source'], 'ai-video')

    def make_scene_project(self):
        self.request('PUT', '/api/fal/key', {'key': KEY})
        pid = json.loads(self.request('POST', '/api/projects', {'title': 'stage1', 'mode': 'script'})[1])['id']
        board = Path(self.temp.name) / f'board-{pid}.png'
        board.write_bytes(self.png())
        asset, _ = self.studio.store.import_asset(pid, board)
        scene = {'id': 'sc-' + pid[:6], 'title': '장면', 'script': '대본', 'duration': 5, 'included': True,
                 'imageAssetId': asset['id'], 'storyboards': [], 'captions': []}
        self.studio.store.mutate(pid, lambda p: p.update(scenes=[scene]))
        body = {'model': 'fast', 'resolution': '768P', 'durationSec': 5, 'prompt': '문을 연다', 'estimatedUsd': PRICE,
                'sceneId': scene['id'], 'imageAssetId': asset['id'], 'boardId': None, 'requestKey': 'route-' + pid[:12]}
        return pid, scene['id'], body

    def test_a_request_cut_off_by_a_closed_app_comes_back_uncertain(self):
        from studio.store import atomic_json
        pid, _, body = self.make_scene_project()
        record = self.studio.fal.prepare(self.studio.store, pid, body)
        self.studio.fal._update(self.studio.store, pid, record['id'], submittingAt='2026-11-26T00:00:00Z')
        atomic_json(self.studio.root / 'jobs' / 'j-cut.json', {'id': 'j-cut', 'kind': 'video-generate', 'projectId': pid,
                                                               'resourceId': record['id'], 'status': 'running', 'progress': .15,
                                                               'message': '영상 생성 요청을 보내는 중', 'createdAt': 'x'})
        restarted = Studio(self.studio.root, ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(restarted.jobs.shutdown)
        stored = restarted.store.get(pid)['aiVideoGenerations'][0]
        self.assertEqual((stored['state'], stored['errorCode']), ('uncertain', 'fal_interrupted'))

    def test_same_request_key_replays_the_record_and_never_posts_twice(self):
        pid, _, body = self.make_scene_project()
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations', body)
        self.assertEqual(status, 202)
        first = json.loads(data)
        self.wait_job(first['job']['id'])
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations', body)
        self.assertEqual(status, 200)
        replay = json.loads(data)
        self.assertEqual(replay['record']['id'], first['record']['id'])
        self.assertEqual(self.fake.methods.count('POST'), 1)
        self.assertEqual(len(self.studio.store.get(pid)['aiVideoGenerations']), 1)

    def test_generate_and_resume_cannot_run_on_the_same_record_at_once(self):
        pid, _, body = self.make_scene_project()
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations', body)
        record_id = json.loads(data)['record']['id']
        self.wait_job(json.loads(data)['job']['id'])
        gate = threading.Event()
        self.studio.jobs.submit('video-generate', lambda progress, cancel: gate.wait(2), pid, record_id)
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations/{record_id}/resume', {})
        self.assertEqual(status, 400)
        self.assertIn('처리 중', json.loads(data)['error'])
        gate.set()

    def test_dismiss_is_refused_while_a_job_owns_the_record(self):
        pid, _, body = self.make_scene_project()
        self.studio.store.mutate(pid, lambda p: p.update(aiVideoGenerations=[{**{'id': 'rec-busy', 'state': 'running', 'sceneId': body['sceneId'],
                                                                                 'estimatedUsd': 0.13, 'requestId': 'x'}}]))
        gate = threading.Event()
        self.studio.jobs.submit('video-generate', lambda progress, cancel: gate.wait(2), pid, 'rec-busy')
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations/rec-busy/dismiss', {})
        self.assertEqual(status, 400)
        self.assertIn('처리 중', json.loads(data)['error'])
        gate.set()

    def test_uncertain_dismiss_needs_the_dashboard_confirmation_and_spend_stays_visible(self):
        pid, _, body = self.make_scene_project()
        self.studio.store.mutate(pid, lambda p: p.update(aiVideoGenerations=[{'id': 'rec-u', 'state': 'uncertain', 'sceneId': body['sceneId'],
                                                                             'estimatedUsd': 0.13, 'requestId': None, 'error': 'x'}]))
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations/rec-u/dismiss', {})
        self.assertEqual(status, 400)
        self.assertIn('대시보드', json.loads(data)['error'])
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations/rec-u/dismiss', {'confirmedDashboard': True})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(self.request('GET', f'/api/fal')[1])['spentEstimateUsd'], 0.13)

    def test_unknown_record_cancel_and_dismiss_fail_cleanly(self):
        self.request('PUT', '/api/fal/key', {'key': KEY})
        pid = json.loads(self.request('POST', '/api/projects', {'title': 'x', 'mode': 'script'})[1])['id']
        status, data = self.request('POST', f'/api/projects/{pid}/video-generations/nope/cancel', {})
        self.assertEqual(status, 400)
        self.assertNotIn(KEY.encode(), data)


if __name__ == '__main__':
    unittest.main()
