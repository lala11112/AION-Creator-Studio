import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio.ai import AIError, AIService
from studio.media import MediaEngine
from studio.scene_split import apply_draft, is_pristine, validated_scenes
from studio.server import Studio, make_server
from studio.store import Conflict, DEFAULT_SCENE, Invalid


class FakeAI:
    provider = 'codex'

    def __init__(self):
        self.requests = []
        self.plan_requests = []

    def structured(self, prompt, progress=None, cancel=None):
        self.requests.append(prompt)
        assert prompt.startswith('Split the planning document')
        return {'scenes': [
            {'title': '문제 제기', 'speaker': '나', 'script': '첫 장면 대본', 'description': '책상 전경'},
            {'title': '결과', 'speaker': '', 'script': '둘째 장면 대본', 'description': ''},
        ]}

    def plan_scene(self, scene, style, **kwargs):
        self.plan_requests.append(kwargs.get('request'))
        return {'description': '책상 장면', 'shotPrompt': 'A desk'}

    def status(self):
        return {'provider': 'codex', 'available': True, 'capabilities': {'planning': True, 'image': False, 'highlights': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class SceneFlowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ai = FakeAI()
        self.studio = Studio(Path(self.temp.name), ai=self.ai, media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)

    def wait(self, job):
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], 'succeeded', state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def project_with_document(self, scenes=None):
        project = self.studio.store.create('기획 영상', 'script')
        self.studio.import_brief(project['id'], {'name': '기획.md', 'text': '첫 장면은 문제를 보여준다.\n둘째 장면은 결과.'})
        if scenes is not None:
            self.studio.store.mutate(project['id'], lambda p: p.update(scenes=scenes))
        return project['id']

    def test_scene_split_replaces_only_an_untouched_default_scene(self):
        pid = self.project_with_document([{**DEFAULT_SCENE, 'id': 'a' * 12}])
        self.assertTrue(is_pristine(self.studio.store.get(pid)['scenes'][0]))
        state = self.wait(self.studio.project_job(pid, 'scene-split', {}))
        self.assertEqual(state['result']['count'], 2)
        draft = self.studio.store.get(pid)['sceneDraft']
        self.assertEqual([item['title'] for item in draft['items']], ['문제 제기', '결과'])
        first, second = [item['id'] for item in draft['items']]
        project = self.studio.apply_scene_split(pid, {'draftId': draft['id'], 'itemIds': [second]})
        self.assertEqual([s['title'] for s in project['scenes']], ['결과'])
        self.assertEqual(project['scenes'][0]['script'], '둘째 장면 대본')
        project = self.studio.apply_scene_split(pid, {'draftId': draft['id'], 'itemIds': [first]})
        self.assertEqual([s['title'] for s in project['scenes']], ['결과', '문제 제기'])
        with self.assertRaises(Invalid):
            self.studio.apply_scene_split(pid, {'draftId': draft['id'], 'itemIds': [first]})

    def test_scene_split_appends_when_the_project_has_user_work(self):
        existing = {**DEFAULT_SCENE, 'id': 'b' * 12, 'script': '내가 쓴 대본'}
        pid = self.project_with_document([existing])
        self.wait(self.studio.project_job(pid, 'scene-split', {}))
        draft = self.studio.store.get(pid)['sceneDraft']
        project = self.studio.apply_scene_split(pid, {'draftId': draft['id'], 'itemIds': [draft['items'][0]['id']]})
        self.assertEqual([s['script'] for s in project['scenes']], ['내가 쓴 대본', '첫 장면 대본'])

    def test_scene_split_draft_is_bound_to_the_document_version(self):
        pid = self.project_with_document()
        self.wait(self.studio.project_job(pid, 'scene-split', {}))
        draft = self.studio.store.get(pid)['sceneDraft']
        self.studio.import_brief(pid, {'name': '새 기획.md', 'text': '완전히 새로운 기획 문서입니다.'})
        with self.assertRaises(Conflict):
            self.studio.apply_scene_split(pid, {'draftId': draft['id'], 'itemIds': [draft['items'][0]['id']]})

    def test_protected_draft_cannot_be_overwritten_by_a_stale_client_save(self):
        pid = self.project_with_document()
        self.wait(self.studio.project_job(pid, 'scene-split', {}))
        stale = self.studio.store.get(pid)
        stale.pop('sceneDraft')
        saved = self.studio.store.save(pid, stale, self.studio.store.get(pid)['revision'])
        self.assertIn('sceneDraft', saved)

    def test_scene_split_validation_rejects_bad_shapes(self):
        self.assertEqual(len(validated_scenes({'scenes': [{'title': 't', 'script': 's'}]})), 1)
        with self.assertRaises(AIError):
            validated_scenes({'scenes': [{'title': 't'}] * 13})
        with self.assertRaises(AIError):
            validated_scenes({'scenes': []})
        with self.assertRaises(AIError):
            validated_scenes({'scenes': [{'title': 1}]})

    def test_apply_refuses_unknown_or_duplicate_items(self):
        project = {'id': 'p', 'brief': {'id': 'doc'}, 'scenes': [{**DEFAULT_SCENE, 'id': 'c' * 12}],
                   'sceneDraft': {'id': 'd1', 'documentId': 'doc', 'items': [{'id': 'i1', 'title': 'x', 'script': 's'}], 'applied': []}}
        with self.assertRaises(Invalid):
            apply_draft(project, 'd1', ['missing'], 'doc')
        with self.assertRaises(Invalid):
            apply_draft(project, 'd1', ['i1', 'i1'], 'doc')
        with self.assertRaises(Invalid):
            apply_draft(project, 'other', ['i1'], 'doc')

    def test_scene_plan_passes_the_user_request_and_limits_it(self):
        pid = self.project_with_document([{**DEFAULT_SCENE, 'id': 'e' * 12, 'script': '대본'}])
        self.wait(self.studio.project_job(pid, 'scene-plan', {'sceneId': 'e' * 12, 'request': '인물을 옆에서 잡아 주세요'}))
        self.assertEqual(self.ai.plan_requests, ['인물을 옆에서 잡아 주세요'])
        service = AIService({'provider': 'codex'}, Path(self.temp.name) / 'ai')
        with self.assertRaises(AIError):
            service.plan_scene({'id': 'x'}, {}, request='가' * 601)

    def test_render_message_names_the_scene_in_korean(self):
        engine = MediaEngine(config_path=self._empty_config())
        project = {'style': {}, 'scenes': [
            {**DEFAULT_SCENE, 'id': 'f' * 12, 'title': '제외된 장면', 'included': False},
            {**DEFAULT_SCENE, 'id': 'g' * 12, 'title': '빈 장면', 'included': True}]}
        with self.assertRaises(ValueError) as caught:
            engine.render(project, lambda _: None, Path(self.temp.name) / 'out')
        self.assertIn("2번 장면 '빈 장면'에 촬영 영상이나 콘티 이미지가 없어요", str(caught.exception))

    def _empty_config(self):
        path = Path(self.temp.name) / 'empty-config.json'
        path.write_text('{}', encoding='utf-8')
        return path


class ChannelRouteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.studio = Studio(Path(self.temp.name), ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.server = make_server(self.studio, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.studio.jobs.shutdown)
        self.cookie = ''

    def request(self, method, path, value=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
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

    def test_scan_route_rejects_unc_paths_with_a_korean_message(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        conn.request('GET', '/?token=' + self.server.launch_token)
        response = conn.getresponse()
        response.read()
        self.assertEqual(response.status, 303)
        self.cookie = response.getheader('Set-Cookie').split(';')[0]
        conn.close()
        status, body = self.request('POST', '/api/channel-setup/scan', {'path': '\\\\server\\share'})
        self.assertEqual(status, 400)
        self.assertIn('네트워크(UNC)', json.loads(body)['error'])


if __name__ == '__main__':
    unittest.main()
