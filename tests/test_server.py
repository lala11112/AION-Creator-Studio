import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from studio.home import HomeTools
from studio.server import Studio, make_server
from studio.store import DEFAULT_SCENE, Invalid
from studio.voice import voice_lines


class FakeAI:
    def status(self):
        return {'provider': 'codex', 'available': True, 'capabilities': {'planning': True, 'image': False, 'highlights': True}, 'message': 'test transport'}
    def plan_scene(self, scene, style, **kwargs):
        return {'description': '책상 장면', 'shotPrompt': 'A desk'}
    def suggest_highlights(self, transcript, style, **kwargs):
        return [{'start': 1, 'end': 3, 'title': '개발 과정', 'reason': '설명'}]


class FakeMedia:
    ffmpeg = __file__
    config = {}
    calls = 0
    def probe(self, path):
        return {'duration': 6, 'width': 1280, 'height': 720, 'audioStreams': []}
    def render(self, project, resolve_asset, output_dir, **kwargs):
        output = output_dir / 'test.mp4'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b'test-video')
        return {'path': str(output), 'duration': 6, 'validation': {'testOnly': True}}
    def transcribe(self, path, output_dir, **kwargs):
        self.calls += 1
        if hasattr(self, 'started'):
            self.started.set()
            self.release.wait(3)
        return {'segments': [{'start': 0, 'end': 5, 'text': '안녕하세요'}], 'engine': 'test-only'}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class ServerTests(unittest.TestCase):
    def setUp(self):
        (Path(__file__).resolve().parents[1] / '.runtime').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.runtime')
        self.studio = Studio(Path(self.temp.name), ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.server = make_server(self.studio, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.cookie = ''

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.studio.jobs.shutdown()
        self.temp.cleanup()

    def request(self, method, path, value=None, raw=None, extra=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {'Cookie': self.cookie}
        if value is not None:
            raw = json.dumps(value).encode()
            headers['Content-Type'] = 'application/json'
        headers.update(extra or {})
        conn.request(method, path, body=raw, headers=headers)
        response = conn.getresponse()
        data = response.read()
        info = response.status, dict(response.getheaders()), data
        conn.close()
        return info

    def login(self):
        status, headers, body = self.request('GET', '/?token=' + self.server.launch_token)
        self.assertEqual(status, 303)
        self.cookie = headers['Set-Cookie'].split(';')[0]

    def test_session_host_origin_and_range_are_enforced(self):
        self.assertEqual(self.request('GET', '/api/bootstrap')[0], 401)
        self.login()
        self.assertEqual(self.request('GET', '/api/bootstrap', extra={'Host': 'evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/projects', {'title': 'x', 'mode': 'script'}, extra={'Origin': 'https://evil.example'})[0], 403)
        p = json.loads(self.request('POST', '/api/projects', {'title': '한 장면', 'mode': 'script'})[2])
        saved = json.loads(self.request('POST', '/api/projects/' + p['id'] + '/assets?name=video.mp4&kind=video', raw=b'123456789')[2])
        status, headers, data = self.request('GET', '/media/' + p['id'] + '/' + saved['asset']['id'], extra={'Range': 'bytes=2-5'})
        self.assertEqual((status, data), (206, b'3456'))
        self.assertEqual(headers['Content-Range'], 'bytes 2-5/9')

    def test_home_state_route(self):
        self.assertEqual(self.request('GET', '/api/home')[0], 401)
        self.login()
        status, _, body = self.request('GET', '/api/home')
        self.assertEqual((status, set(json.loads(body))), (200, {'series', 'projects', 'game'}))

    def test_draft_state_route(self):
        self.login()
        p = json.loads(self.request('POST', '/api/projects', {'title': '편', 'mode': 'script'})[2])
        status, _, body = self.request('GET', '/api/projects/' + p['id'] + '/draft')
        self.assertEqual((status, json.loads(body)), (200, {'job': None, 'topic': None, 'error': None}))

    def use_fake_ai(self, **kwargs):
        from studio import ai_router
        try:
            from ai_fixture import FakeAI as FakeRouterAI
        except ImportError:  # run as tests.test_server
            from tests.ai_fixture import FakeAI as FakeRouterAI
        fake = FakeRouterAI(**kwargs)
        ai_router.FAKE = fake
        self.addCleanup(setattr, ai_router, 'FAKE', None)
        return fake

    def test_ai_routes(self):
        fake = self.use_fake_ai(statuses={'gemini': 'login'})
        self.login()
        status, _, body = self.request('GET', '/api/ai')
        state = json.loads(body)
        self.assertEqual((status, set(state)), (200, {'ai', 'legacy', 'unset', 'resolved', 'connections'}))
        self.assertEqual((state['unset'], state['legacy'], state['ai']['main']), (True, False, ''))
        self.assertEqual(state['connections']['claude']['status'], 'unchecked')
        self.assertEqual(fake.checks, [])
        status, _, body = self.request('POST', '/api/ai/check', {'ai': 'gemini'})
        self.assertEqual((status, json.loads(body)['connections']['gemini']['status']), (200, 'login'))
        self.assertEqual(fake.checks, ['gemini'])
        status, _, body = self.request('POST', '/api/ai/check', {})
        self.assertEqual(fake.checks, ['gemini', 'claude', 'codex', 'gemini'])
        self.assertEqual(self.request('POST', '/api/ai/check', {'ai': 'gpt'})[0], 400)
        empty = {'ai': '', 'model': '', 'effort': ''}
        block = {'main': 'claude', 'model': '', 'effort': '', 'parts': {'topic': empty, 'draft': empty, 'game': empty}}
        status, _, body = self.request('PUT', '/api/settings', {'ai': block})
        saved = json.loads(body)
        self.assertEqual((status, saved['ai']['main'], saved['aiLegacy']), (200, 'claude', False))
        self.assertEqual(json.loads(self.request('GET', '/api/ai')[2])['resolved']['draft']['label'], 'Claude Code')
        self.assertEqual(self.request('PUT', '/api/settings', {'ai': {**block, 'main': 'gpt'}})[0], 400)

    def test_setup_routes(self):
        from studio import setup_tools
        fake = self.use_fake_ai(statuses={'claude': 'login'})

        class Runner:
            installed, logins = [], []

            def present(self, tool):
                return None if tool in ('claude', 'codex', 'gemini') else tool != 'obs'

            def install(self, tool, progress, cancel):
                self.installed.append(tool)

            def login(self, tool):
                self.logins.append(tool)
        setup_tools.RUNNER = Runner()
        self.addCleanup(setattr, setup_tools, 'RUNNER', None)
        self.assertEqual(self.request('GET', '/api/setup')[0], 401)
        self.login()
        status, _, body = self.request('GET', '/api/setup')
        state = json.loads(body)
        self.assertEqual((status, set(state), state['missing']), (200, {'items', 'unset', 'missing'}, []))
        self.assertEqual([item['id'] for item in state['items']], ['claude', 'codex', 'gemini', 'ffmpeg', 'git', 'uv', 'obs'])
        self.assertEqual(fake.checks, [])
        status, _, body = self.request('POST', '/api/setup/check', {'scope': 'used'})
        self.assertEqual((status, json.loads(body)['missing'], fake.checks), (200, ['claude'], ['claude']))
        status, _, body = self.request('POST', '/api/setup/login', {'tool': 'claude'})
        self.assertEqual((status, json.loads(body), Runner.logins), (200, {'tool': 'claude', 'opened': True}, ['claude']))
        for path, value in (('install', {'tool': 'node'}), ('install', {}), ('login', {'tool': 'obs'}), ('check', {'tool': 'x'})):
            self.assertEqual(self.request('POST', '/api/setup/' + path, value)[0], 400, path)
        status, _, body = self.request('POST', '/api/setup/install', {'tool': 'obs'})
        job = json.loads(body)['job']
        self.assertEqual((status, job['kind']), (200, 'setup-install'))
        for _ in range(200):
            job = json.loads(self.request('GET', '/api/jobs/' + job['id'])[2])
            if job['status'] not in ('queued', 'running'):
                break
            time.sleep(.02)
        # The stand-in left OBS absent: the job says so instead of calling it done.
        self.assertEqual((job['status'], Runner.installed), ('failed', ['obs']))
        self.assertIn('OBS Studio 설치는 끝났는데', job['error'])

    def test_a_job_refused_for_no_ai_carries_the_code(self):
        fake = self.use_fake_ai(answer={'topics': []})
        self.login()
        pid = json.loads(self.request('POST', '/api/projects', {'title': '편', 'mode': 'script'})[2])['id']
        status, _, body = self.request('POST', f'/api/projects/{pid}/topic-suggest', {})
        self.assertEqual((status, json.loads(body)), (400, {'error': '쓸 AI를 골라 주세요.', 'code': 'ai_unset', 'ai': None}))
        self.assertEqual(fake.calls, [])

    def test_a_failed_ai_job_carries_the_code(self):
        from studio.ai import AIError
        fake = self.use_fake_ai(error=AIError('사용 한도에 닿았어요.'))
        self.login()
        empty = {'ai': '', 'model': '', 'effort': ''}
        self.request('PUT', '/api/settings', {'ai': {'main': 'gemini', 'model': '', 'effort': '',
                                                     'parts': {'topic': empty, 'draft': empty, 'game': empty}}})
        pid = json.loads(self.request('POST', '/api/projects', {'title': '편', 'mode': 'script'})[2])['id']
        status, _, body = self.request('POST', f'/api/projects/{pid}/topic-suggest', {})
        job = json.loads(body)['job']
        for _ in range(200):
            job = json.loads(self.request('GET', f'/api/jobs/{job["id"]}')[2])
            if job['status'] not in ('queued', 'running'):
                break
            time.sleep(.02)
        self.assertEqual((job['status'], job['errorCode']), ('failed', 'failed'))
        self.assertEqual(job['error'], 'Gemini: 사용 한도에 닿았어요.')
        self.assertEqual(fake.calls, [('gemini', 'topic')])

    def test_home_connect_route_rejects_a_folder_that_is_not_a_unity_game(self):
        self.login()
        status, _, body = self.request('POST', '/api/home/connect', {'path': self.temp.name})
        self.assertEqual((status, json.loads(body)['error']),
                         (400, '유니티 게임 폴더가 아니에요. Assets 폴더가 있는 곳을 골라 주세요.'))
        self.assertEqual(self.studio.series.state()['items'], [])

    def test_home_clip_routes(self):
        self.login()
        sid = self.studio.series.create({'name': '내 게임', 'gameProjectPath': self.temp.name})['id']
        self.assertEqual(self.request('GET', f'/api/series/{sid}/home-clip')[0], 400)       # nothing filmed yet
        self.assertEqual(self.request('GET', '/api/series/../home-clip')[0], 400)
        def wait(game, output, timeout=120, cancel=None, poll=.5):
            Path(output).write_bytes(b'0123456789')
            return {'ok': True}
        self.studio.home.tools = HomeTools(submit_capture=lambda game, request: request['output'], wait=wait,
                                           editor_open=lambda game: True)
        self.studio.home._shoot(self.studio.series.get(sid), False, threading.Event())
        status, headers, data = self.request('GET', f'/api/series/{sid}/home-clip', extra={'Range': 'bytes=0-1'})
        self.assertEqual((status, data, headers['Content-Type']), (206, b'01', 'video/mp4'))
        self.assertEqual(self.request('POST', '/api/home/clip', {'seriesId': 'nobody'})[0], 400)
        self.assertEqual(self.request('GET', '/api/home')[0], 200)

    def test_series_play_route(self):
        plays = []

        class Closed:                                   # a stand-in for the play window: never a real one in tests
            def poll(self):
                return 0

        self.studio.home.tools = HomeTools(play=lambda folder, scene=None, seed=0: plays.append(scene) or Closed())
        sid = self.studio.series.create({'name': '점프 게임', 'gameKind': 'python'})['id']
        unity = self.studio.series.create({'name': '내 게임', 'gameProjectPath': self.temp.name})['id']
        self.assertEqual(self.request('POST', f'/api/series/{sid}/play', {})[0], 401)
        self.login()
        status, _, body = self.request('POST', f'/api/series/{sid}/play', {})
        self.assertEqual((status, json.loads(body)['error']), (400, '아직 만든 게임이 없어요'))
        folder = self.studio.root / 'pygames' / sid
        folder.mkdir(parents=True)
        (folder / 'game.py').write_text('TITLE = "점프"\n', encoding='utf-8')
        status, _, body = self.request('POST', f'/api/series/{sid}/play', {})
        self.assertEqual((status, json.loads(body)), (200, {'ok': True}))
        self.assertEqual(self.request('POST', f'/api/series/{unity}/play', {})[0], 400)
        self.assertEqual(plays, [None])

    def test_line_edit_route(self):
        self.login()
        pid = json.loads(self.request('POST', '/api/projects', {'title': '편', 'mode': 'script'})[2])['id']
        self.studio.store.mutate(pid, lambda p: p.update(scenes=[
            {**DEFAULT_SCENE, 'id': 's1', 'script': '[하이작]\n첫 줄\n둘째 줄', 'cuts': []}]))
        key = voice_lines(self.studio.store.get(pid))[0]['key']
        status, _, body = self.request('POST', f'/api/projects/{pid}/line-edit', {'op': 'change', 'key': key, 'text': '고친 줄'})
        answer = json.loads(body)
        self.assertEqual((status, answer['project']['scenes'][0]['script']), (200, '[하이작]\n고친 줄\n둘째 줄'))
        self.assertEqual(answer['key'], voice_lines(answer['project'])[0]['key'])
        status, _, body = self.request('POST', f'/api/projects/{pid}/line-edit', {'op': 'change', 'key': key, 'text': '없는 줄'})
        self.assertEqual(status, 400)
        self.assertIn('대본이 바뀌었어요', json.loads(body)['error'])

    def test_the_obs_password_is_write_only(self):
        self.login()
        with patch('studio.secret_store.protect', side_effect=lambda b, *a: b), patch('studio.secret_store.unprotect', side_effect=lambda b: b):
            status, _, body = self.request('PUT', '/api/obs/password', {'password': 'hunter2'})
            self.assertEqual((status, json.loads(body)), (200, {'obsPasswordSet': True}))
            status, _, body = self.request('GET', '/api/bootstrap')
        self.assertEqual(status, 200)
        self.assertNotIn(b'hunter2', body)
        self.assertTrue(json.loads(body)['settings']['obsPasswordSet'])

    def test_app_scripts_keep_their_type_when_the_registry_says_text_plain(self):
        # Windows can map .js to text/plain in the registry; with nosniff the app window would stay blank.
        web = Path(self.temp.name) / 'web'
        web.mkdir()
        (web / 'app.js').write_text('export {};', encoding='utf-8')
        (web / 'index.html').write_text('<!doctype html>', encoding='utf-8')
        self.server.web_root = web.resolve()
        self.login()
        with patch('studio.server.mimetypes.guess_type', return_value=('text/plain', None)):
            status, headers, _ = self.request('GET', '/app.js')
        self.assertEqual(status, 200)
        self.assertTrue(headers['Content-Type'].startswith('text/javascript'), headers['Content-Type'])

    def manual_web_root(self, with_pdf):
        web = Path(self.temp.name) / 'web'
        (web / 'guide').mkdir(parents=True)
        if with_pdf:
            (web / 'guide' / 'guide.pdf').write_bytes(b'%PDF-1.7\n')
        self.server.web_root = web.resolve()
        calls = []
        self.server.manual_opener = calls.append
        return web.resolve(), calls

    def test_manual_open_opens_the_bundled_pdf_only(self):
        web, calls = self.manual_web_root(with_pdf=True)
        self.assertEqual(self.request('POST', '/api/manual/open', {'path': 'C:/Windows/win.ini'})[0], 401)
        self.login()
        self.assertEqual(self.request('POST', '/api/manual/open', {}, extra={'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(calls, [])
        status, _, body = self.request('POST', '/api/manual/open', {'path': 'C:/Windows/win.ini'})
        self.assertEqual((status, json.loads(body)), (200, {'ok': True}))
        self.assertEqual(calls, [str(web / 'guide' / 'guide.pdf')])

    def test_manual_open_without_pdf(self):
        _, calls = self.manual_web_root(with_pdf=False)
        self.login()
        status, _, body = self.request('POST', '/api/manual/open', {})
        self.assertEqual((status, json.loads(body)['error']), (400, '설명서 파일을 찾지 못했어요.'))
        self.assertEqual(calls, [])

    def test_tool_open_starts_only_what_the_engine_finds(self):
        self.assertIsNone(self.server.tool_starter)                 # the real starter unless a test puts in a fake
        starts = []

        class Loading:                                              # a stand-in for the editor: never a real one in tests
            def poll(self):
                return None

        self.server.tool_starter = lambda args, cwd=None: starts.append((args, cwd)) or Loading()
        game = Path(self.temp.name) / 'game'
        (game / 'Assets').mkdir(parents=True)
        sid = self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(game)})['id']
        pid = self.studio.new_project('편', 'script', sid)['id']
        self.assertEqual(self.request('POST', f'/api/projects/{pid}/tool-open', {'tool': 'unity'})[0], 401)
        self.login()
        editor = Path(self.temp.name) / 'Unity.exe'
        with patch('studio.toolopen.unity_version', lambda root: '6000.3.22f1'), \
                patch('studio.toolopen.unity_editor', lambda version: editor):
            status, _, body = self.request('POST', f'/api/projects/{pid}/tool-open', {'tool': 'unity', 'path': 'C:/x.exe'})
            self.assertEqual((status, json.loads(body)), (200, {'tool': 'unity', 'state': 'starting'}))
            self.assertEqual(starts, [([str(editor), '-projectPath', str(game)], None)])
            status, _, body = self.request('POST', f'/api/projects/{pid}/tool-open', {'tool': 'notepad', 'path': 'C:/x.exe'})
        self.assertEqual((status, json.loads(body)), (400, {'error': '열 수 없는 프로그램이에요.', 'code': 'tool_unknown'}))
        self.assertEqual(len(starts), 1)
        self.assertNotIn('C:/x.exe', json.dumps(starts))

    def test_open_folder_shows_the_finished_file_only(self):
        self.assertIsNone(self.server.folder_opener)                # Explorer unless a test puts in a fake
        calls = []
        self.server.folder_opener = calls.append
        pid = self.studio.store.create('편', 'script')['id']
        output = self.studio.store.project_dir(pid) / 'exports' / 'out.mp4'
        output.parent.mkdir(parents=True)
        output.write_bytes(b'video')
        eid = self.studio.store.register_export(pid, output, 6, {}, 1)['id']
        self.assertEqual(self.request('POST', f'/api/exports/{pid}/{eid}/open-folder', {'path': 'C:/x'})[0], 401)
        self.login()
        status, _, body = self.request('POST', f'/api/exports/{pid}/{eid}/open-folder', {'path': 'C:/x'})
        self.assertEqual((status, json.loads(body)), (200, {'ok': True}))
        self.assertEqual(calls, [self.studio.store.resolve_export(pid, eid)])
        missing = self.request('GET', f'/api/exports/{pid}/nobody')
        status, _, body = self.request('POST', f'/api/exports/{pid}/nobody/open-folder', {'path': 'C:/x'})
        self.assertEqual((status, body), (missing[0], missing[2]))
        self.assertEqual(status, 400)
        self.assertEqual(len(calls), 1)

    def test_publish_routes_and_the_files_made_beside_an_export(self):
        pid = self.studio.store.create('2단 점프 넣기', 'script')['id']
        folder = self.studio.store.project_dir(pid) / 'exports' / 'made'
        folder.mkdir(parents=True)
        for name, data in (('video.mp4', b'wide'), ('shorts.mp4', b'tall'), ('thumbnail.jpg', b'picture')):
            (folder / name).write_bytes(data)
        beside = {part: {'name': name, 'relativePath': f'exports/made/{name}', 'size': 4}
                  for part, name in (('shorts', 'shorts.mp4'), ('thumbnail', 'thumbnail.jpg'))}
        eid = self.studio.store.register_export(pid, folder / 'video.mp4', 6, {}, 1, extra=beside)['id']
        plain = folder / 'plain.mp4'
        plain.write_bytes(b'old')
        old = self.studio.store.register_export(pid, plain, 6, {}, 1)['id']
        self.assertEqual(self.request('GET', f'/api/projects/{pid}/publish')[0], 401)
        self.assertEqual(self.request('GET', f'/api/exports/{pid}/{eid}/shorts')[0], 401)
        self.login()

        status, _, body = self.request('GET', f'/api/projects/{pid}/publish')
        state = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual((state['words']['hook'], state['words']['source'], state['bgm']['choice']), ('2단 점프 넣기', 'topic', 'auto'))
        self.assertEqual(state['limits'], {'hook': 18, 'thumbnail': 12})
        self.assertEqual([t['id'] for t in state['bgm']['tracks']], ['bright', 'chill', 'tense', 'proud'])
        self.assertIsNone(state['changedAt'])

        status, _, body = self.request('POST', f'/api/projects/{pid}/publish-apply', {'hook': '한 번 더 뛰면?', 'bgm': 'chill'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['publish']['mine'], {'hook': '한 번 더 뛰면?'})
        state = json.loads(self.request('GET', f'/api/projects/{pid}/publish')[2])
        self.assertEqual((state['words']['hook'], state['words']['source'], state['bgm']['choice']), ('한 번 더 뛰면?', 'mine', 'chill'))
        self.assertTrue(state['changedAt'])
        for bad in ({'hook': 'x' * 19}, {'bgm': 'nobody'}, {}):
            self.assertEqual(self.request('POST', f'/api/projects/{pid}/publish-apply', bad)[0], 400)
        # The creator's own words go away with an empty line; a saved project never carries them off.
        self.request('POST', f'/api/projects/{pid}/publish-apply', {'hook': ''})
        self.assertEqual(json.loads(self.request('GET', f'/api/projects/{pid}/publish')[2])['words']['source'], 'topic')

        self.assertEqual(self.request('GET', f'/api/exports/{pid}/{eid}/shorts')[2], b'tall')
        status, headers, body = self.request('GET', f'/api/exports/{pid}/{eid}/thumbnail?download=1')
        self.assertEqual((status, body), (200, b'picture'))
        self.assertIn('attachment', headers.get('Content-Disposition', ''))
        self.assertEqual(self.request('GET', f'/api/exports/{pid}/{eid}')[2], b'wide')
        self.assertEqual(self.request('GET', f'/api/exports/{pid}/{old}/shorts')[0], 400)      # made before, or with it off
        self.assertEqual(self.request('GET', f'/api/exports/{pid}/{eid}/other')[0], 404)

    def test_finish_switches_are_saved_and_typed(self):
        self.assertNotIn('videoFinish', self.studio.public_settings())
        saved = self.studio.set_settings({'videoFinish': False, 'videoShorts': True})
        self.assertEqual((saved['videoFinish'], saved['videoShorts']), (False, True))
        self.assertNotIn('videoBgm', saved)
        with self.assertRaisesRegex(Invalid, '영상 다듬기'):
            self.studio.set_settings({'videoHook': 'yes'})
        self.assertIs(self.studio.public_settings()['videoFinish'], False)

    def test_rejected_request_with_a_body_still_receives_its_403(self):
        # Regression for C-15: the 403 was sent before the body was read, so Windows reset the socket.
        self.login()
        body = json.dumps({'title': 'x' * (512 * 1024), 'mode': 'script'}).encode()
        status, headers, data = self.request('POST', '/api/projects', raw=body,
                                             extra={'Origin': 'https://evil.example', 'Content-Type': 'application/json'})
        self.assertEqual(status, 403)
        self.assertIn('다른 사이트', json.loads(data)['error'])

    def test_already_uploaded_export_needs_an_explicit_duplicate_flag(self):
        p = self.studio.store.create('dup', 'script')
        self.studio.store.mutate(p['id'], lambda v: v.update(exports=[
            {'id': 'exp1', 'name': 'out.mp4', 'youtube': {'url': 'https://youtu.be/x', 'status': 'private'}}]))
        with self.assertRaisesRegex(Invalid, '이미 올렸어요'):
            self.studio.project_job(p['id'], 'upload', {'exportId': 'exp1', 'metadata': {}, 'confirmationToken': 't'})

    def test_script_to_job_to_export_and_revision_conflict(self):
        self.login()
        p = json.loads(self.request('POST', '/api/projects', {'title': '테스트', 'mode': 'script'})[2])
        p['scenes'] = [{'id': 'scene1', 'title': 'scene', 'script': '내 대본', 'duration': 6, 'included': True}]
        path = '/api/projects/' + p['id']
        status, _, data = self.request('PUT', path, {'project': p, 'expectedRevision': p['revision']})
        self.assertEqual(status, 200)
        self.assertEqual(self.request('PUT', path, {'project': p, 'expectedRevision': p['revision']})[0], 409)
        job = json.loads(self.request('POST', path + '/scene-plan', {'sceneId': 'scene1'})[2])['job']
        self.wait_job(job)
        p = json.loads(self.request('GET', path)[2])
        self.assertEqual(p['scenes'][0]['script'], '내 대본')
        self.assertEqual(p['scenes'][0]['description'], '책상 장면')
        job = json.loads(self.request('POST', path + '/render', {})[2])['job']
        self.wait_job(job)
        p = json.loads(self.request('GET', path)[2])
        self.assertEqual(len(p['exports']), 1)
        self.assertEqual(self.request('GET', '/api/exports/' + p['id'] + '/' + p['exports'][0]['id'])[2], b'test-video')

    def wait_job(self, job):
        for _ in range(100):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], 'succeeded', state)
                return state
            time.sleep(.02)
        self.fail('job did not complete')

    def test_highlights_reuse_only_matching_source_track_transcription(self):
        self.login()
        p = self.studio.store.create('source', 'highlight')
        import io
        asset, _ = self.studio.store.add_stream(p['id'], 'clip.mp4', 'video', io.BytesIO(b'media'), 5)
        self.wait_job(self.studio.project_job(p['id'], 'transcribe', {'assetId': asset['id']}))
        self.wait_job(self.studio.project_job(p['id'], 'highlights', {'assetId': asset['id']}))
        self.assertEqual(self.studio.media.calls, 1)
        self.wait_job(self.studio.project_job(p['id'], 'highlights', {'assetId': asset['id'], 'audioStream': 1}))
        self.assertEqual(self.studio.media.calls, 2)

    def test_transcription_does_not_apply_stale_captions_after_duration_edit(self):
        p = self.studio.store.create('scene', 'script')
        import io
        asset, p = self.studio.store.add_stream(p['id'], 'voice.wav', 'audio', io.BytesIO(b'voice'), 5)
        p['scenes'] = [{'id': 's', 'duration': 6, 'voiceAssetId': asset['id'], 'captions': []}]
        p = self.studio.store.save(p['id'], p, p['revision'])
        self.studio.media.started = threading.Event()
        self.studio.media.release = threading.Event()
        job = self.studio.project_job(p['id'], 'transcribe', {'sceneId': 's'})
        self.assertTrue(self.studio.media.started.wait(2))
        self.studio.store.mutate(p['id'], lambda value: value['scenes'][0].update(duration=2))
        self.studio.media.release.set()
        for _ in range(100):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                break
            time.sleep(.02)
        self.assertEqual(state['status'], 'failed')
        self.assertEqual(self.studio.store.get(p['id'])['scenes'][0]['captions'], [])

    def test_unsupported_preview_uses_proxy_but_keeps_original_for_edit(self):
        self.login()
        def preview(path, output_dir, **kwargs):
            output_dir.mkdir(parents=True, exist_ok=True)
            output = output_dir / 'browser.mp4'
            output.write_bytes(b'proxy-video')
            return {'path': str(output), 'duration': 6}
        self.studio.media.preview = preview
        p = self.studio.store.create('proxy', 'highlight')
        response = json.loads(self.request('POST', '/api/projects/' + p['id'] + '/assets?name=clip.mkv&kind=video', raw=b'original')[2])
        self.wait_job(response['job'])
        asset_id = response['asset']['id']
        self.assertEqual(self.studio.store.resolve_asset(p['id'], asset_id).read_bytes(), b'original')
        self.assertEqual(self.request('GET', '/media/' + p['id'] + '/' + asset_id)[2], b'proxy-video')

if __name__ == '__main__':
    unittest.main()
