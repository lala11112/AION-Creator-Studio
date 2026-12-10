import copy
import dataclasses
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from studio.ai import AIError
from studio.build import BuildService, BuildTools
from studio.gamegit import head, is_clean
from studio.obs import ObsAuthError, ObsRecorder
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid, now
from studio.toolopen import ToolClosed
from studio.unity_project import KEPT_COMMIT

from studio import ai_router

try:
    from test_obs import FakeObs, refused
    from ai_fixture import legacy_settings
except ImportError:  # run as tests.test_build
    from tests.test_obs import FakeObs, refused
    from tests.ai_fixture import legacy_settings


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8',
                          check=True).stdout.strip()


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False}


DEV = {'source': 'dev', 'content': '기둥 배치', 'camera': None, 'effects': []}
DEMO = {'source': 'demo', 'content': '기둥 너머 공격', 'camera': 'game', 'effects': []}
SCREEN = {'source': 'screen', 'content': '브라우저', 'camera': None, 'effects': []}


class Game:
    """Stand-ins for Claude, the Unity mailbox and OBS; the git repository is real."""

    def __init__(self, repo):
        self.repo = repo
        self.plans, self.prompts, self.test_results, self.captures = [], [], [], []
        self.obs = FakeObs()
        self.editor = True
        self.minimized = False
        self.obs_up = False     # whether an obs64.exe process runs: never this PC's real state
        self.pauses, self.lapses, self.keepers = [], [], []
        self.playing, self.calmed = False, []   # the Editor's Play mode before a run, and each tidy after one

    def agent(self, prompt, cwd, *, mcp_config_path, cancel=None, on_event=None, **options):
        self.prompts.append(prompt)
        self.options = options
        on_event(time.time(), 'tool', 'unity: manage_scene')
        return self.plans.pop(0)()

    def write(self, name, text='x', menu='하이작/첫 결투/자동 시연/기둥'):
        def run():
            (self.repo / name).write_text(text, encoding='utf-8')
            return {'ok': True, 'summary': f'{name} 추가', 'changed': True, 'demoMenu': menu,
                    'model': 'claude-opus-5-5', 'turns': 3}
        return run

    def submit_tests(self, game):
        return 'tests'

    def submit_capture(self, game, request):
        Path(request['output']).write_bytes(b'not really a video')
        self.captures.append(request)
        return 'capture'

    def wait(self, game, request_id, timeout=120, cancel=None, poll=.5):
        if request_id == 'tests':
            result = self.test_results.pop(0)
            if isinstance(result, Exception):   # Unity did not answer
                raise result
            return result
        request = self.captures[-1]
        return {'id': 'cap', 'ok': True, 'output': request['output'], 'frames': 360, 'demoRan': True,
                'uiHidden': bool(request.get('hideUi')), 'unityVersion': '6000.3.22f1', 'recorderVersion': '5.1.7'}

    def tools(self):
        return BuildTools(agent=self.agent, submit_tests=self.submit_tests, submit_capture=self.submit_capture,
                          wait=self.wait, obs=lambda scene: ObsRecorder(lambda: self.obs, scene),
                          editor_open=lambda game: self.editor, editor_minimized=lambda game: self.minimized, claude_ready=lambda: True,
                          mcp_config=lambda game: {'mcpServers': {}}, obs_running=lambda: self.obs_up,
                          pause=self.pauses.append, lapse=self.lapse, dialogs=self.dialogs,
                          play_stopped=lambda game: not self.playing, calm=self.calmed.append)

    def dialogs(self, root, told):
        # The keeper of Unity's question boxes (unity_dialogs.Keeper), without a window: it answers one on the way in.
        game = self

        class Keeper:
            answered = [{'title': 'The open scene(s) have been modified externally', 'button': 'Reload', 'note': ''}]

            def __enter__(self):
                game.keepers.append(['in', str(root)])
                told('바깥에서 바뀐 씬을 유니티가 다시 불러오게 했어요.')
                return self

            def __exit__(self, *_):
                game.keepers[-1].append('out')
                return False
        return Keeper()

    def lapse(self, root, output, ffmpeg):
        # The fast-forward film of the editor's window (winshot.WindowLapse), without a window.
        game = self

        class Lapse:
            def start(self):
                game.lapses.append(str(output))
                return {'startedAt': 'start', 'startedEpoch': 1.0, 'previousScene': None, 'lapse': True}

            def stop(self, started):
                return {'path': str(output), 'stoppedAt': 'stop', 'frames': 40}
        return Lapse()


PASS = {'ok': True, 'passed': 14, 'failed': 0, 'error': '', 'failures': ''}
FAIL = {'ok': False, 'passed': 13, 'failed': 1, 'error': '테스트 1개가 실패했어요.',
        'failures': 'ArenaIntegrationTests.PillarBlocks: expected 1 hit\n'}


class BuildFlowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.repo = root / '게임'
        self.repo.mkdir()
        git(self.repo, 'init', '-q')
        git(self.repo, 'config', 'user.name', 'AION Test')
        git(self.repo, 'config', 'user.email', 'aion@example.invalid')
        (self.repo / '.gitignore').write_text('AionCapture/\n', encoding='utf-8')
        (self.repo / 'start.txt').write_text('처음', encoding='utf-8')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'start')
        self.start = head(self.repo)
        legacy_settings(root / 'data')
        self.studio = Studio(root / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.settings.update(gameProjectPath=str(self.repo), mediaRoot=str(root / 'media'), obsScene='AION 개발 녹화')
        self.game = Game(self.repo)
        self.service = BuildService(self.studio, self.game.tools())
        self.pid = self.confirmed_project()

    def confirmed_project(self):
        pid = self.studio.new_project('편', 'script')['id']
        scenes = [{'id': 's1', 'title': '기둥', 'script': '[하이작]\n기둥 뒤는 안전하겠죠', 'duration': 6, 'cuts': [{**DEV, 'id': 'c1'}, {**DEMO, 'id': 'c2'}]},
                  {'id': 's2', 'title': '브라우저', 'script': '[하이작]\n검색해 볼게요', 'duration': 4, 'cuts': [{**SCREEN, 'id': 'c3'}]},
                  {'id': 's3', 'title': '999', 'script': '[하이작]\n자 개쉽죠', 'duration': 5, 'cuts': [{**DEMO, 'id': 'c4'}]}]

        def confirm(project):
            project['scenes'] = [{**copy.deepcopy(DEFAULT_SCENE), **s} for s in scenes]
            project['episode'] = {**project['episode'], 'topic': {'id': 't', 'title': '거의 이겼는데, 공격력 999'},
                                  'recipe': {'skeleton': 'try_fail'}, 'confirmedAt': now()}
        self.studio.store.mutate(pid, confirm)
        return pid

    def run_job(self, job, expect='succeeded'):
        for _ in range(500):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], expect, state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def scene(self, sid):
        return self.studio.store.get(self.pid)['production']['scenes'][sid]

    def footage(self):
        return ((self.studio.store.get(self.pid).get('footage') or {}).get('cuts')) or {}

    def test_scene_is_built_tested_committed_and_previewed(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'preview')
        self.assertEqual(record['checkpoint'], self.start)
        self.assertEqual(record['commit'], head(self.repo))
        self.assertIn('장면 1', git(self.repo, 'log', '-1', '--format=%s'))
        self.assertEqual(record['tests'], {'passed': 14, 'failed': 0})
        self.assertEqual(record['recording']['path'], 'D:/HaijakMedia/2026-11-03 10-00-00.mp4')
        self.assertEqual(self.game.obs.calls, [('scene', 'AION 개발 녹화'), ('start',), ('stop',), ('scene', '평소 장면')])
        self.assertEqual(self.game.captures[0]['demoMenu'], '하이작/첫 결투/자동 시연/기둥')
        project = self.studio.store.get(self.pid)
        self.assertIn(record['previewAssetId'], [a['id'] for a in project['assets']])
        self.assertTrue(Path(record['eventsFile']).read_text(encoding='utf-8').strip())
        self.assertNotIn('s2', project['production']['scenes'])  # screen-only scenes need no game work
        self.assertNotIn('s3', project['production']['scenes'])  # waits until the preview is decided
        self.assertIn('기둥 뒤는 안전하겠죠', self.game.prompts[0])

    def test_unitys_question_boxes_are_answered_for_as_long_as_a_run_lasts(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        said = []
        real = self.studio.jobs.submit

        def submit(kind, work, *args, **kwargs):
            return real(kind, lambda progress, cancel: work(lambda at, text='': (said.append(text), progress(at, text))[1], cancel),
                        *args, **kwargs)
        self.studio.jobs.submit = submit
        done = self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(done['result'], {'scenes': 1, 'dialogs': ['The open scene(s) have been modified externally']})
        # Kept from before the series' models go in until the clip is filmed, and let go when the run ends.
        self.assertEqual(self.game.keepers, [['in', str(self.repo), 'out']])
        self.assertIn('유니티 대화상자 · 바깥에서 바뀐 씬을 유니티가 다시 불러오게 했어요.', said)
        self.assertEqual(self.scene('s1')['status'], 'preview')
        # Filming a clip again is a run in the editor too.
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        self.assertEqual(self.game.keepers, [['in', str(self.repo), 'out'], ['in', str(self.repo), 'out']])

    def choose_game_ai(self, game):
        empty = {'ai': '', 'model': '', 'effort': ''}
        self.studio.set_settings({'ai': {'main': 'claude', 'model': '', 'effort': '',
                                         'parts': {'topic': empty, 'draft': empty, 'game': {**empty, **game}}}})

    def test_unity_build_refused_for_other_ai(self):
        for ai in ('gemini', 'codex'):
            with self.subTest(ai=ai):
                self.choose_game_ai({'ai': ai})
                self.game.plans = [self.game.write('pillar.txt')]
                # F10: the code reaches the HTTP error body (as ai_unset does), so the screen offers the settings.
                with self.assertRaises(AIError) as caught:
                    self.service.start(self.pid, {})
                self.assertEqual(str(caught.exception), ai_router.UNITY_ONLY)
                self.assertEqual(caught.exception.code, 'ai_unity_only')
                self.assertEqual(self.game.prompts, [])
                self.assertIsNone(self.service.active_job(self.pid))

    def test_model_and_effort_reach_agent(self):
        self.choose_game_ai({'ai': 'claude', 'model': 'opus', 'effort': 'high'})
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual((self.game.options.get('model'), self.game.options.get('effort')), ('opus', 'high'))

    def test_legacy_settings_build_with_tool_defaults(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual((self.game.options.get('model'), self.game.options.get('effort')), (None, None))

    def test_active_job_is_reported_while_running(self):
        import threading
        gate = threading.Event()
        def slow():
            gate.wait(5)
            return self.game.write('pillar.txt')()
        self.game.plans = [slow]
        self.game.test_results = [PASS]
        job = self.service.start(self.pid, {})
        self.assertEqual(self.service.active_job(self.pid)['id'], job['id'])
        gate.set()
        self.run_job(job)
        self.assertIsNone(self.service.active_job(self.pid))

    def test_failed_tests_retry_once_then_stash(self):
        self.game.plans = [self.game.write('broken.txt', '1'), self.game.write('broken.txt', '2')]
        self.game.test_results = [FAIL, FAIL]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertEqual(record['attempts'], 2)
        self.assertIn('PillarBlocks', self.game.prompts[1])
        self.assertIn('테스트', record['error'])
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(head(self.repo), self.start)
        self.assertIn('AION 실패한 시도', git(self.repo, 'stash', 'list'))
        self.assertEqual(record['stash'], 'stash@{0}')

    def stopped_after_the_ai(self, plan=None):
        """A scene the AI finished, whose test run never came back: Unity had a box open and answered nothing."""
        self.game.plans = [plan or self.game.write('shrine.txt')]
        self.game.test_results = [Invalid("'editor status' did not complete: 모달 대화상자가 열려 있습니다: Save Scene")]
        self.run_job(self.service.start(self.pid, {}))
        return self.scene('s1')

    def test_a_kept_attempt_is_taken_up_again_without_the_ai(self):
        record = self.stopped_after_the_ai()
        self.assertEqual((record['status'], record['stash']), ('needs_check', 'stash@{0}'))
        # What the AI said of its work is kept with the attempt: its demo is what the clip runs.
        self.assertEqual((record['demoMenu'], record['model'], record['summary'], record['demoSeconds'] > 0),
                         ('하이작/첫 결투/자동 시연/기둥', 'claude-opus-5-5', 'shrine.txt 추가', True))
        self.assertFalse((self.repo / 'shrine.txt').exists())
        # Taken up: no AI, the tests once, then the commit and the clip as after a build.
        self.game.test_results = [PASS]
        job = self.service.resume(self.pid, {'sceneId': 's1'})
        self.assertEqual((job['kind'], job['resourceId']), ('production-resume', 'game'))
        self.assertEqual(self.run_job(job)['result'], {'sceneId': 's1', 'status': 'preview'})
        record = self.scene('s1')
        self.assertEqual(len(self.game.prompts), 1)
        self.assertEqual((record['status'], record['commit']), ('preview', head(self.repo)))
        self.assertEqual(git(self.repo, 'log', '-1', '--format=%s'), 'AION 장면 1: 기둥')
        self.assertTrue((self.repo / 'shrine.txt').is_file())
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(git(self.repo, 'stash', 'list'), '')
        self.assertEqual((record['error'], record['stash'], record['tests']), (None, None, {'passed': 14, 'failed': 0}))
        self.assertEqual(record['clip']['demoMenu'], '하이작/첫 결투/자동 시연/기둥')
        self.assertEqual(self.game.captures[0]['demoMenu'], '하이작/첫 결투/자동 시연/기둥')
        self.assertEqual(self.game.keepers[-1], ['in', str(self.repo), 'out'])
        # From here it is a scene like any other: accepted, and its change can be undone.
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.scene('s1')['status'], 'done')

    def test_a_kept_attempt_that_fails_its_tests_is_kept_again(self):
        self.stopped_after_the_ai()
        self.game.test_results = [FAIL]
        done = self.run_job(self.service.resume(self.pid, {'sceneId': 's1'}))
        self.assertEqual(done['result'], {'sceneId': 's1', 'status': 'needs_check'})
        record = self.scene('s1')
        self.assertEqual((record['status'], record['stash']), ('needs_check', 'stash@{0}'))
        self.assertIn('이어서 확인했지만 테스트를 통과하지 못했어요', record['error'])
        self.assertIn('PillarBlocks', record['error'])
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(head(self.repo), self.start)
        self.assertEqual(len(git(self.repo, 'stash', 'list').splitlines()), 1)
        self.assertEqual(self.game.captures, [])
        # Unity not answering again keeps it the same way, and it can be taken up once more.
        self.game.test_results = [Invalid('유니티가 답하지 않아요'), PASS]
        self.run_job(self.service.resume(self.pid, {'sceneId': 's1'}))
        self.assertEqual((self.scene('s1')['status'], self.scene('s1')['error']), ('needs_check', '유니티가 답하지 않아요'))
        self.run_job(self.service.resume(self.pid, {'sceneId': 's1'}))
        self.assertEqual((self.scene('s1')['status'], self.scene('s1')['error']), ('preview', None))

    def test_taking_up_is_refused_when_nothing_is_kept_or_the_game_moved_on(self):
        with self.assertRaisesRegex(Invalid, '장면을 찾지 못했어요'):
            self.service.resume(self.pid, {'sceneId': 's1'})
        self.stopped_after_the_ai()
        self.game.editor = False
        with self.assertRaises(ToolClosed):
            self.service.resume(self.pid, {'sceneId': 's1'})
        self.game.editor = True
        # The game changed after the attempt was kept: it may not fit any more.
        (self.repo / 'other.txt').write_text('손으로 고침', encoding='utf-8')
        with self.assertRaisesRegex(Invalid, '보관한 뒤에 게임이 바뀌어서'):
            self.service.resume(self.pid, {'sceneId': 's1'})
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', '손으로 고침')
        with self.assertRaisesRegex(Invalid, '보관한 뒤에 게임이 바뀌어서'):
            self.service.resume(self.pid, {'sceneId': 's1'})
        self.assertEqual(len(git(self.repo, 'stash', 'list').splitlines()), 1)
        # A scene that stopped with nothing kept (the AI changed no file) has nothing to take up.
        self.studio.store.mutate(self.pid, lambda project: project['production']['scenes']['s1'].update(stash=None))
        with self.assertRaisesRegex(Invalid, '보관해 둔 시도가 있는 장면만'):
            self.service.resume(self.pid, {'sceneId': 's1'})

    def test_an_attempt_kept_before_demos_were_remembered_finds_its_demo_in_its_own_files(self):
        def shrine():
            (self.repo / 'Editor').mkdir()
            # The menu's path is a constant here, as the AI often writes it.
            (self.repo / 'Editor' / '신사 시연.cs').write_text(
                '[MenuItem("Tools/정리")]\nstatic void Tidy() {}\npublic const string MenuPath = "딸깍/네온 신사";\n'
                '[MenuItem(MenuPath)]\nstatic void Run() {}\n', encoding='utf-8')
            (self.repo / 'Editor' / '글자.cs').write_text('string label = "딸깍/메뉴가 아닌 글자";', encoding='utf-8')
            (self.repo / 'start.txt').write_text('[MenuItem("딸깍/코드가 아닌 파일")]', encoding='utf-8')
            return {'ok': True, 'summary': '신사를 세웠어요', 'changed': True, 'demoMenu': '딸깍/네온 신사', 'model': 'm', 'turns': 1}
        self.stopped_after_the_ai(shrine)

        def older(project):
            for key in ('demoMenu', 'stashNote', 'demoSeconds', 'model'):
                project['production']['scenes']['s1'].pop(key)
        self.studio.store.mutate(self.pid, older)
        self.game.test_results = [PASS]
        self.run_job(self.service.resume(self.pid, {'sceneId': 's1'}))
        record = self.scene('s1')
        self.assertEqual((record['status'], record['clip']['demoMenu']), ('preview', '딸깍/네온 신사'))
        self.assertEqual(record['demoSeconds'], self.game.captures[0]['seconds'])
        # A clip filmed without its demo (the record lost it) finds the demo in the scene's commit when filmed again.
        self.studio.store.mutate(self.pid, lambda project: project['production']['scenes']['s1'].update(demoMenu=None))
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        record = self.scene('s1')
        self.assertEqual((record['demoMenu'], record['clip']['demoMenu'], self.game.captures[-1]['demoMenu']),
                         ('딸깍/네온 신사',) * 3)

    def test_an_os_error_mid_attempt_still_stashes_and_needs_check(self):
        def broken():
            (self.repo / 'half.txt').write_text('반쯤', encoding='utf-8')
            raise OSError('events log is locked')
        self.game.plans = [broken]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('events log is locked', record['error'])
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(len(self.game.calmed), 1)   # the Play mode the AI left on is stopped by the app

    def test_a_play_mode_the_user_started_is_not_ended_and_a_finished_run_needs_no_tidy(self):
        def broken():
            raise OSError('events log is locked')
        self.game.playing, self.game.plans = True, [broken]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual((self.scene('s1')['status'], self.game.calmed), ('needs_check', []))

    def test_a_failed_stash_still_ends_the_scene_in_needs_check(self):
        from unittest.mock import patch
        def limit():
            (self.repo / 'half.txt').write_text('반쯤', encoding='utf-8')
            raise AIError('Claude 작업이 실패했어요: usage limit')
        self.game.plans = [limit]
        with patch('studio.build.stash_attempt', side_effect=Invalid('git 작업에 실패했어요: index.lock exists')):
            self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIsNone(record['stash'])
        self.assertIn('git stash에 보관하지 못했어요', record['error'])

    def test_an_obs_error_when_stopping_still_finishes_the_scene(self):
        from unittest.mock import patch
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        with patch.object(ObsRecorder, 'stop', side_effect=ConnectionResetError('obs websocket closed')):
            self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'preview')
        self.assertIn('obs websocket closed', record['recording']['error'])

    def test_agent_error_keeps_the_game_clean(self):
        def limit():
            (self.repo / 'half.txt').write_text('반쯤', encoding='utf-8')
            raise AIError('Claude 작업이 실패했어요: usage limit')
        self.game.plans = [limit]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('usage limit', record['error'])
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(self.game.obs.calls, [('scene', 'AION 개발 녹화'), ('start',), ('stop',), ('scene', '평소 장면')])

    def test_scene_without_commit_is_filmed_and_stops(self):
        # The game already shows the scene: nothing is committed, but its clip is still the scene's footage to look at.
        self.game.plans = [lambda: {'ok': True, 'summary': '이미 보여 줄 수 있어요', 'changed': False,
                                    'demoMenu': '하이작/첫 결투/자동 시연/기둥', 'model': 'm', 'turns': 1}]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual((record['status'], record['commit']), ('preview', None))
        self.assertTrue(Path(record['clip']['path']).is_file())
        self.assertEqual(len(self.game.captures), 1)
        self.assertNotIn('s3', self.studio.store.get(self.pid)['production']['scenes'])  # waits for the answer
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'revert'})  # "이 장면 건너뛰기": nothing to undo in git
        self.assertEqual((self.scene('s1')['status'], head(self.repo)), ('reverted', self.start))

    def test_failed_clip_still_stops_and_can_be_accepted(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        def no_answer(*args, **kwargs):
            raise Invalid('유니티가 응답하지 않아요.')
        self.game.submit_capture = no_answer
        self.service.tools = self.game.tools()
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual((record['status'], record['clip']), ('preview', None))
        self.assertIn('응답하지', record['previewError'])
        self.assertEqual(record['commit'], head(self.repo))  # the game change stands
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.scene('s1')['status'], 'done')
        self.assertEqual(self.footage(), {})  # the cut stays empty for the automatic capture of the last step

    def test_clip_request_hides_ui_and_runs_8_seconds(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        request = self.game.captures[0]
        self.assertEqual((request['seconds'], request['camera'], request.get('hideUi')), (8, 'game', True))
        clip = self.scene('s1')['clip']
        self.assertEqual({k: clip[k] for k in ('seconds', 'demoRan', 'uiHidden', 'demoMenu')},
                         {'seconds': 6.0, 'demoRan': True, 'uiHidden': True, 'demoMenu': '하이작/첫 결투/자동 시연/기둥'})
        self.assertEqual(clip['path'], request['output'])
        self.assertFalse(self.scene('s1').get('showUi'))

    def test_clip_runs_as_long_as_the_scene_speaks(self):
        # Real run 2026-12-04: four lines spoke for 15 s over an 8 s clip, so every scene's picture played twice.
        def longer(project):
            # Four lines of 3 s and one cut: .4 + 12 + .9 + .4 = 13.7 s on screen.
            project['scenes'][0].update(script='\n'.join(['[하이작]', *['가' * 21] * 4]), cuts=[{**DEMO, 'id': 'c2'}])
        self.studio.store.mutate(self.pid, longer)
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.game.captures[0]['seconds'], 15)
        # The agent is told the same length, so its demo keeps moving for all of it.
        self.assertIn('AION이 그 시연을 15초 동안 찍는다. 15초 내내 움직임이 이어져야 한다.', self.game.prompts[0])
        # The length stays with the scene: its demo is filmed again for as long as it was made to move, also after
        # the lines grew (a longer demo takes building the scene again).
        self.assertEqual(self.scene('s1').get('demoSeconds'), 15)
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script='\n'.join(['[하이작]', *['가' * 21] * 8])))
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        self.assertEqual(self.game.captures[1]['seconds'], 15)

    def test_reshoot_of_a_scene_from_before_clips_followed_the_lines_runs_8_seconds(self):
        # Its demo was made for 8 s (or stops sooner): filmed longer, the rest of the clip would be a still picture.
        def longer(project):
            project['scenes'][0].update(script='\n'.join(['[하이작]', *['가' * 21] * 4]), cuts=[{**DEMO, 'id': 'c2'}])
        self.studio.store.mutate(self.pid, longer)
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.studio.store.mutate(self.pid, lambda p: p['production']['scenes']['s1'].pop('demoSeconds', None))
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        self.assertEqual(self.game.captures[1]['seconds'], 8)

    def test_clip_length_falls_back_to_the_requested_seconds(self):
        def longer(project):
            project['scenes'][0].update(script='\n'.join(['[하이작]', *['가' * 21] * 4]), cuts=[{**DEMO, 'id': 'c2'}])
        self.studio.store.mutate(self.pid, longer)
        answer = self.game.wait
        self.game.wait = lambda *a, **k: {k2: v for k2, v in answer(*a, **k).items() if k2 != 'frames'}
        self.service.tools = self.game.tools()
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.scene('s1')['clip']['seconds'], 15.0)  # an editor that reports no frame count

    def test_accept_writes_clip_as_first_empty_capture_cut(self):
        mine = {'source': 'file', 'path': 'D:/mine.mp4', 'media': 'video', 'duration': 3, 'via': 'pick', 'at': now()}
        def prepare(project):
            project['scenes'][0]['cuts'].append({**DEMO, 'id': 'c9', 'source': 'camera'})
            project['footage'] = {'cuts': {'c2': mine}}
        self.studio.store.mutate(self.pid, prepare)
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.footage(), {'c2': mine})  # nothing is written before the user accepts
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        cuts, clip = self.footage(), self.scene('s1')['clip']
        self.assertEqual(cuts['c2'], mine)  # a cut that already has footage is left alone
        self.assertEqual({k: cuts['c9'][k] for k in ('source', 'path', 'media', 'duration', 'demoRan', 'sceneClip')},
                         {'source': 'capture', 'path': clip['path'], 'media': 'video', 'duration': 6.0, 'demoRan': True,
                          'sceneClip': 's1'})
        self.assertTrue(cuts['c9']['at'])
        self.assertEqual(set(cuts), {'c2', 'c9'})  # the dev cut c1 is not a capture cut

    def test_accept_leaves_footage_alone_when_every_capture_cut_has_some(self):
        mine = {'source': 'file', 'path': 'D:/mine.mp4', 'media': 'video', 'duration': 3, 'via': 'pick', 'at': now()}
        self.studio.store.mutate(self.pid, lambda p: p.update(footage={'cuts': {'c2': mine}}))
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.footage(), {'c2': mine})

    def test_redo_and_revert_drop_scene_clip_footage_only(self):
        mine = {'source': 'file', 'path': 'D:/mine.mp4', 'media': 'video', 'duration': 3, 'via': 'pick', 'at': now()}
        self.game.plans = [self.game.write('pillar.txt'), self.game.write('pillar2.txt')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.studio.store.mutate(self.pid, lambda p: p['footage']['cuts'].update(c1=mine))  # a file the user attached
        self.assertEqual(set(self.footage()), {'c1', 'c2'})
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'redo', 'note': '기둥을 더 굵게'})
        self.assertEqual(self.footage(), {'c1': mine})
        self.run_job(self.service.start(self.pid, {}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.footage()['c2']['sceneClip'], 's1')
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'revert'})
        self.assertEqual(self.footage(), {'c1': mine})
        self.assertEqual(self.scene('s1')['status'], 'reverted')

    def previewed(self):
        """Scene 1 built and filmed once, waiting for the creator's answer."""
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        return self.scene('s1')

    def series(self):
        """A series with this game. The first series is the default one, so the episode made before it is its episode."""
        return self.studio.series.create({'name': '내 게임', 'gameProjectPath': str(self.repo),
                                          'mediaRoot': self.studio.settings['mediaRoot'], 'obsScene': 'AION 개발 녹화'})['id']

    def capture_fails(self):
        def no_answer(*args, **kwargs):
            raise Invalid('유니티가 응답하지 않아요.')
        self.game.submit_capture = no_answer
        self.service.tools = self.game.tools()

    def test_reshoot_keeps_preview_and_calls_no_ai(self):
        before, commit, obs = self.previewed(), head(self.repo), list(self.game.obs.calls)
        job = self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': False}))
        after = self.scene('s1')
        self.assertEqual((job['kind'], job['resourceId']), ('production-reshoot', 'game'))
        self.assertEqual((after['status'], after['commit'], head(self.repo)), ('preview', commit, commit))
        # Only the camera ran: no agent, no test run (the empty list would raise), no OBS recording.
        self.assertEqual((len(self.game.prompts), self.game.test_results, self.game.obs.calls), (1, [], obs))
        first, second = self.game.captures
        same = ('seconds', 'camera', 'demoMenu', 'hideUi')
        self.assertEqual({k: second[k] for k in same}, {k: first[k] for k in same})
        self.assertNotEqual(after['previewAssetId'], before['previewAssetId'])      # the new clip takes the old one's place
        self.assertEqual((after['clip']['path'], after['previewError']), (second['output'], None))
        self.assertEqual((after['summary'], after['tests']), (before['summary'], before['tests']))
        self.assertEqual(self.footage(), {})                                        # still nothing written before the answer

    def test_reshoot_with_ui_sends_no_hide_ui_and_records_show_ui(self):
        self.previewed()
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        self.assertNotIn('hideUi', self.game.captures[1])
        record = self.scene('s1')
        self.assertEqual((record['showUi'], record['clip']['uiHidden']), (True, False))
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': False}))    # and back again
        self.assertIs(self.game.captures[2].get('hideUi'), True)
        record = self.scene('s1')
        self.assertEqual((record['showUi'], record['clip']['uiHidden']), (False, True))

    def test_reshoot_only_from_preview(self):
        ask = {'sceneId': 's1', 'showUi': False}
        with self.assertRaisesRegex(Invalid, '장면을 찾지 못했어요'):
            self.service.reshoot(self.pid, ask)                                     # nothing is built yet
        self.previewed()
        for bad in ({'sceneId': 'nobody'}, {}, None, {'sceneId': ['s1']}):
            with self.subTest(bad), self.assertRaisesRegex(Invalid, '장면을 찾지 못했어요'):
                self.service.reshoot(self.pid, bad)
        self.game.editor = False
        with self.assertRaisesRegex(Invalid, '유니티에서 게임 프로젝트를 열어 주세요'):
            self.service.reshoot(self.pid, ask)
        self.game.editor = True
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        with self.assertRaisesRegex(Invalid, '확인을 기다리는 장면만'):
            self.service.reshoot(self.pid, ask)
        self.assertEqual(len(self.game.captures), 1)

    def test_reshoot_is_refused_while_the_game_is_busy(self):
        import threading
        self.previewed()
        release = threading.Event()
        other = self.studio.jobs.submit('footage-capture', lambda progress, cancel: release.wait(5), 'p1', 'game')
        with self.assertRaisesRegex(Invalid, '끝난 뒤에 다시 찍어 주세요'):
            self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True})
        release.set()
        self.run_job(other)
        self.assertEqual(len(self.game.captures), 1)

    def test_failed_reshoot_keeps_the_clip_in_place(self):
        before = self.previewed()
        self.capture_fails()
        failed = self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}), 'failed')
        self.assertIn('응답하지', failed['error'])
        self.assertEqual(self.scene('s1'), before)        # the clip, the choice and the state are those of before

    def test_reshoot_films_a_scene_whose_first_clip_failed(self):
        working = self.game.submit_capture
        self.capture_fails()
        self.assertEqual((self.previewed()['status'], self.scene('s1')['clip']), ('preview', None))
        self.game.submit_capture = working
        self.service.tools = self.game.tools()
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': False}))
        record = self.scene('s1')
        self.assertEqual((record['status'], record['previewError'], record['clip']['uiHidden']), ('preview', None, True))
        self.assertEqual(self.game.captures[0]['demoMenu'], '하이작/첫 결투/자동 시연/기둥')   # the demo the build named

    def test_accept_adopts_hidden_ui_clip_for_home(self):
        sid = self.series()
        clip = self.previewed()['clip']
        self.assertIsNone(self.studio.home.state()['game']['clip'])                 # nothing hangs before the answer
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        home = self.studio.home.state()['game']['clip']
        self.assertEqual((home['uiHidden'], home['demoMenu']), (True, '하이작/첫 결투/자동 시연/기둥'))
        self.assertEqual(self.studio.home.clip_path(sid).read_bytes(), Path(clip['path']).read_bytes())
        self.assertTrue(Path(clip['path']).is_file())                               # a copy: the episode keeps its file
        self.assertEqual(len(self.game.captures), 1)                                # nothing is filmed for the home screen

    def test_accept_survives_home_failure(self):
        sid = self.series()
        clip = self.previewed()['clip']
        Path(clip['path']).unlink()                                                 # the file to copy is gone
        project = self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(project['production']['scenes']['s1']['status'], 'done')
        self.assertEqual(self.footage()['c2']['sceneClip'], 's1')
        self.assertIsNone(self.studio.home.state()['game']['clip'])
        self.assertEqual(list((self.studio.root / 'home' / sid).glob('clip-*.mp4')), [])   # no half-made file is left

    def test_ui_clip_is_not_adopted(self):
        self.series()
        self.previewed()
        self.run_job(self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.scene('s1')['status'], 'done')
        self.assertIsNone(self.studio.home.state()['game']['clip'])

    def test_accept_without_a_series_hangs_nothing(self):
        self.previewed()                                                            # an episode from before series existed
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.scene('s1')['status'], 'done')
        self.assertFalse((self.studio.root / 'home').exists())

    def test_new_draft_episode_starts_without_obs(self):
        # New drafts have demo and camera cuts only: no OBS scene, no OBS, no recording.
        self.studio.settings['obsScene'] = ''
        self.studio.store.mutate(self.pid, lambda p: [s.update(cuts=[c for c in s['cuts'] if c['source'] != 'dev'])
                                                      for s in p['scenes']])
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual((record['status'], record['recording']), ('preview', None))
        self.assertEqual(self.game.obs.calls, [])

    def test_start_and_reshoot_are_refused_while_a_draft_is_on_its_way(self):
        import threading
        gate = threading.Event()
        self.addCleanup(gate.set)
        draft = self.studio.jobs.submit('episode-draft', lambda progress, cancel: gate.wait(5), self.pid, 'episode')
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {})
        self.assertIn('줄거리를 받는 중', str(caught.exception))
        self.studio.store.mutate(self.pid, lambda p: p.setdefault('production', {}).setdefault('scenes', {})
                                 .update({'s3': {'status': 'preview'}}))
        with self.assertRaises(Invalid) as caught:
            self.service.reshoot(self.pid, {'sceneId': 's3'})
        self.assertIn('줄거리를 받는 중', str(caught.exception))
        self.assertEqual((self.game.prompts, self.game.captures, head(self.repo)), ([], [], self.start))
        gate.set()
        self.run_job(draft)

    def test_refuses_to_start_when_not_ready(self):
        (self.repo / 'mine.txt').write_text('사용자 변경', encoding='utf-8')
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})
        (self.repo / 'mine.txt').unlink()
        self.game.editor = False
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})
        self.game.editor = True
        self.studio.store.mutate(self.pid, lambda p: p['episode'].update(confirmedAt=None))
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})

    def test_a_repository_the_app_keeps_commits_what_the_user_changed_by_hand(self):
        # A project the app made (unity_project.py): its user never runs git, so nothing is asked of them.
        git(self.repo, 'config', '--local', 'aion.managed', 'true')
        (self.repo / 'mine.txt').write_text('유니티에서 직접 옮긴 것', encoding='utf-8')
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'preview')
        self.assertEqual(git(self.repo, 'log', '--format=%s').splitlines()[1], KEPT_COMMIT)
        # The checkpoint is the game as the user left it: undoing the scene keeps their change.
        self.assertEqual(git(self.repo, 'show', '--stat', '--format=', record['checkpoint']).split()[0], 'mine.txt')
        self.assertNotEqual(record['checkpoint'], self.start)

    def test_a_game_folder_that_is_no_repository_says_what_to_do(self):
        plain = Path(self.temp.name) / '그냥 폴더'
        plain.mkdir()
        self.studio.settings.update(gameProjectPath=str(plain))
        with self.assertRaises(Invalid) as raised:
            self.service.start(self.pid, {})
        self.assertIn('git 저장소가 아니라', str(raised.exception))
        self.assertFalse((plain / '.git').exists())

    def test_a_project_the_app_made_becomes_a_repository_at_its_first_scene(self):
        # git was installed after the project was made (the setup sheet): the mark the app left says it may.
        made = Path(self.temp.name) / '달빛 점프'
        made.mkdir()
        (made / 'ttalkkak-pd.json').write_text('{"madeBy": "딸깍 PD"}', encoding='utf-8')
        (made / 'start.txt').write_text('처음', encoding='utf-8')
        self.studio.settings.update(gameProjectPath=str(made))
        game = Game(made)
        game.plans, game.test_results = [game.write('jump.txt', menu='딸깍/점프 시연')], [PASS]
        service = BuildService(self.studio, game.tools())
        self.run_job(service.start(self.pid, {}))
        self.assertEqual(self.scene('s1')['status'], 'preview')
        self.assertEqual(len(git(made, 'log', '--format=%s').splitlines()), 2)
        self.assertEqual(game.captures[0]['demoMenu'], '딸깍/점프 시연')
        # The order is written for this game: its own demo prefix, the Unity project at the top of the repository.
        self.assertIn('없으면 `딸깍/` 아래에 새로 만든다.', game.prompts[0])
        self.assertIn('유니티 프로젝트는 저장소의 맨 위 폴더다.', game.prompts[0])

    def test_dev_recording_without_an_obs_scene_films_the_editor_window(self):
        # Real run 11/4: with no scene chosen, OBS recorded its current scene — another game on the user's screen.
        # So without a chosen scene OBS is never asked: the editor's own window is filmed fast-forward instead.
        self.studio.settings['obsScene'] = ''
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.game.obs.calls, [])
        recording = self.scene('s1')['recording']
        self.assertEqual(self.game.lapses, [recording['path']])
        self.assertTrue(recording['lapse'])
        self.assertTrue(Path(recording['path']).name.startswith('scene-1-dev-'))
        self.assertEqual(self.scene('s1')['status'], 'preview')

    def test_dev_recording_needs_the_unity_window_open(self):
        # OBS records a minimized Unity window as black frames (seen on 11/4).
        self.game.minimized = True
        with self.assertRaises(Invalid) as caught:
            self.service.start(self.pid, {})
        self.assertIn('최소화', str(caught.exception))

    def test_closed_unity_refusals_carry_a_code(self):
        # The screen answers this code with [유니티 열기]; the sentence stays the one shown before.
        self.game.editor = False
        with self.assertRaises(ToolClosed) as caught:
            self.service.start(self.pid, {})
        self.assertEqual((str(caught.exception), caught.exception.code), ('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed'))
        self.game.editor = True
        self.previewed()
        self.game.editor = False
        with self.assertRaises(ToolClosed) as caught:
            self.service.reshoot(self.pid, {'sceneId': 's1', 'showUi': True})
        self.assertEqual((str(caught.exception), caught.exception.code), ('유니티에서 게임 프로젝트를 열어 주세요.', 'unity_closed'))

    def test_unreachable_obs_says_closed_only_when_no_obs_runs(self):
        # The websocket can fail with OBS running (websocket off): then [OBS 열기] would open nothing new.
        # A running OBS whose websocket never answers is tried 3 more times, 2 s apart, then refused as before.
        message = 'OBS를 켜 주세요. AI가 게임을 고치는 과정을 녹화해요.'
        for running, code, pauses in ((False, 'obs_closed', []), (True, None, [2, 2, 2])):
            with self.subTest(running=running):
                self.game.obs_up, self.game.pauses[:] = running, []
                self.service.tools = dataclasses.replace(self.game.tools(), obs=lambda scene: ObsRecorder(refused, scene))
                with self.assertRaises(Invalid) as caught:
                    self.service.start(self.pid, {})
                self.assertEqual((str(caught.exception), getattr(caught.exception, 'code', None)), (message, code))
                self.assertEqual(self.game.pauses, pauses)

        def wrong_password():
            raise RuntimeError('failed to identify client with the server, please check connection settings')
        self.game.obs_up, self.game.pauses[:] = True, []
        self.service.tools = dataclasses.replace(self.game.tools(), obs=lambda scene: ObsRecorder(wrong_password, scene))
        with self.assertRaises(ObsAuthError) as caught:
            self.service.start(self.pid, {})
        self.assertIsNone(getattr(caught.exception, 'code', None))
        self.assertEqual((self.game.prompts, self.game.pauses), ([], []))      # a wrong password is not retried

    def test_obs_that_just_came_up_is_tried_again(self):
        # OBS's process exists a few seconds before its websocket answers (the board already says "OBS가 켜졌어요").
        tries = []

        def slow_websocket():
            tries.append(1)
            if len(tries) == 1:
                refused()
            return self.game.obs
        self.game.obs_up = True
        self.service.tools = dataclasses.replace(self.game.tools(), obs=lambda scene: ObsRecorder(slow_websocket, scene))
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.game.pauses, [2])
        self.assertEqual(self.scene('s1')['status'], 'preview')

    def test_missing_obs_scene_does_not_wait_for_obs(self):
        self.game.obs_up = True
        self.studio.settings['obsScene'] = ''
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.game.pauses, [])

    def test_obs_already_recording_is_left_alone(self):
        self.game.obs = FakeObs(recording=True)
        self.game.plans = [self.game.write('pillar.txt')]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('이미 녹화 중', record['error'])
        self.assertEqual(self.game.obs.calls, [])
        self.assertEqual(self.game.prompts, [])

    def test_accept_then_next_scene(self):
        self.game.plans = [self.game.write('pillar.txt'), self.game.write('nine.txt')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        with self.assertRaisesRegex(Invalid, '이대로 쓰고 다음 장면'):
            self.service.start(self.pid, {})  # the scene clip must be decided first
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.assertEqual(self.scene('s1')['status'], 'done')
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.scene('s3')['status'], 'preview')
        self.assertEqual(self.scene('s3')['checkpoint'], self.scene('s1')['commit'])

    def test_revert_makes_a_revert_commit(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        built = self.scene('s1')['commit']
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'revert'})
        record = self.scene('s1')
        self.assertEqual(record['status'], 'reverted')
        self.assertFalse((self.repo / 'pillar.txt').exists())
        self.assertEqual(git(self.repo, 'rev-list', '--count', f'{self.start}..HEAD'), '2')
        self.assertEqual(record['revertCommit'], head(self.repo))
        self.assertNotEqual(head(self.repo), built)

    def test_redo_reverts_and_builds_again_with_the_note(self):
        self.game.plans = [self.game.write('pillar.txt', '얇은 기둥'), self.game.write('pillar.txt', '굵은 기둥')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'redo', 'note': '기둥을 더 굵게'})
        self.assertEqual(self.scene('s1')['status'], 'waiting')
        self.run_job(self.service.start(self.pid, {}))
        self.assertIn('기둥을 더 굵게', self.game.prompts[1])
        self.assertEqual((self.repo / 'pillar.txt').read_text(encoding='utf-8'), '굵은 기둥')
        self.assertEqual(self.scene('s1')['status'], 'preview')
        self.assertIsNone(self.scene('s1').get('note'))

    def test_only_the_latest_scene_can_be_undone(self):
        self.game.plans = [self.game.write('pillar.txt'), self.game.write('nine.txt')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'accept'})
        self.run_job(self.service.start(self.pid, {}))
        with self.assertRaises(Invalid):
            self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'revert'})
        self.service.decide(self.pid, {'sceneId': 's3', 'decision': 'revert'})
        self.assertEqual(self.scene('s3')['status'], 'reverted')

    def test_preview_check_off_writes_footage_and_goes_on(self):
        self.studio.settings['previewCheck'] = False
        self.game.plans = [self.game.write('pillar.txt'), self.game.write('nine.txt')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual((self.scene('s1')['status'], self.scene('s3')['status']), ('done', 'done'))
        self.assertEqual(len(self.game.captures), 2)
        self.assertEqual({k: v['sceneClip'] for k, v in self.footage().items()}, {'c2': 's1', 'c4': 's3'})

    def test_scene_left_running_by_a_closed_app_is_built_again(self):
        self.studio.store.mutate(self.pid, lambda p: p.update(production={'scenes': {'s1': {'status': 'running'}}}))
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.scene('s1')['status'], 'preview')

    def test_commit_is_kept_when_the_app_closes_during_the_preview(self):
        # Review finding: the commit was saved only with the preview, so a crash lost the undo.
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        def closed(*args, **kwargs):
            raise ValueError('app closed')
        self.game.submit_capture = closed
        self.service.tools = self.game.tools()
        self.run_job(self.service.start(self.pid, {}), expect='failed')
        record = self.scene('s1')
        self.assertEqual((record['status'], record['commit']), ('running', head(self.repo)))
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})  # the committed scene comes back as a preview to decide on
        record = self.scene('s1')
        self.assertEqual(record['status'], 'preview')
        self.assertTrue(record['previewError'])
        self.service.decide(self.pid, {'sceneId': 's1', 'decision': 'revert'})
        self.assertFalse((self.repo / 'pillar.txt').exists())

    def test_rejected_commit_keeps_the_attempt_and_the_game_clean(self):
        # Review finding: a failing commit left staged changes and a scene stuck 'running'. Repository hooks no
        # longer run for AION's git (test_gamegit), so the failure (e.g. no git identity) is made at the commit.
        from unittest.mock import patch
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        with patch('studio.build.commit_all', side_effect=Invalid('git 작업에 실패했어요: Please tell me who you are')):
            self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('커밋', record['error'])
        self.assertTrue(is_clean(self.repo))
        self.assertEqual(head(self.repo), self.start)
        self.assertEqual(record['stash'], 'stash@{0}')

    def test_a_recording_left_on_by_a_closed_app_is_stopped_and_the_scene_restored(self):
        # Red team: the start of AION's recording was never saved, so after a crash OBS recorded until the disk filled.
        self.game.obs.recording, self.game.obs.began, self.game.obs.scene = True, time.time() - 100, 'AION 개발 녹화'
        left = {'startedAt': 'x', 'startedEpoch': time.time() - 100, 'previousScene': '평소 장면', 'path': None}
        self.studio.store.mutate(self.pid, lambda p: p.update(production={'scenes': {'s1': {'status': 'running', 'commit': None, 'recording': left}}}))
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.game.obs.calls[:2], [('stop',), ('scene', '평소 장면')])
        self.assertEqual(self.scene('s1')['status'], 'preview')  # then built again as usual

    def test_the_start_of_a_recording_is_saved_before_the_agent_runs(self):
        seen = {}
        def look():
            seen['recording'] = self.scene('s1')['recording']
            return self.game.write('pillar.txt')()
        self.game.plans = [look]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertTrue(seen['recording']['startedEpoch'])
        self.assertEqual(seen['recording']['previousScene'], '평소 장면')

    def test_a_change_to_git_config_or_hooks_is_never_committed(self):
        # Security review: AION committed whatever the agent left, including git settings that run programs.
        def plant():
            (self.repo / '.git' / 'hooks' / 'post-checkout').write_text('#!/bin/sh\necho x\n', encoding='utf-8')
            return self.game.write('pillar.txt')()
        self.game.plans = [plant]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('.git/hooks', record['error'])
        self.assertEqual(head(self.repo), self.start)

    def test_zero_tests_run_is_not_a_pass(self):
        # Red team: deleting or disabling the tests gave 0 passed / 0 failed, which AION committed.
        none = {'ok': True, 'passed': 0, 'failed': 0, 'error': '', 'failures': ''}
        self.game.plans = [self.game.write('pillar.txt'), self.game.write('pillar.txt', 'y')]
        self.game.test_results = [none, none]
        self.run_job(self.service.start(self.pid, {}))
        record = self.scene('s1')
        self.assertEqual(record['status'], 'needs_check')
        self.assertIn('0개', record['error'])
        self.assertIn('하나도 실행되지 않았어요', self.game.prompts[1])
        self.assertEqual(head(self.repo), self.start)

    def test_a_preview_left_by_a_removed_scene_does_not_block_production(self):
        # API review: the board only shows current scenes, so an orphaned preview blocked [제작 시작] for good.
        self.studio.store.mutate(self.pid, lambda p: p.update(production={'scenes': {'gone': {'status': 'preview', 'commit': 'abc'}}}))
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.scene('s1')['status'], 'preview')

    def test_one_production_run_per_game(self):
        # Review finding: another episode could undo or start on the same game while a run was going.
        import threading
        gate = threading.Event()
        def slow():
            gate.wait(5)
            return self.game.write('pillar.txt')()
        other = self.confirmed_project()
        self.studio.store.mutate(other, lambda p: p.update(production={'scenes': {'s1': {'status': 'preview', 'commit': None}}}))
        self.game.plans = [slow]
        self.game.test_results = [PASS]
        job = self.service.start(self.pid, {})
        # The messages pin the busy guard: without it, start would still refuse (the seeded preview) for another reason.
        with self.assertRaisesRegex(Invalid, '제작이 이미 진행 중'):
            self.service.start(other, {})
        with self.assertRaisesRegex(Invalid, '제작이 진행 중'):
            self.service.decide(other, {'sceneId': 's1', 'decision': 'revert'})
        gate.set()
        self.run_job(job)

    def test_game_folder_is_fixed_for_the_whole_run(self):
        # Review finding: changing the setting mid-run sent the next scene to an unchecked repository.
        self.studio.settings['previewCheck'] = False
        elsewhere = Path(self.temp.name) / '다른 게임'
        elsewhere.mkdir()
        def first():
            self.studio.settings['gameProjectPath'] = str(elsewhere)
            return self.game.write('pillar.txt')()
        self.game.plans = [first, self.game.write('nine.txt')]
        self.game.test_results = [PASS, PASS]
        self.run_job(self.service.start(self.pid, {}))
        self.assertEqual(self.scene('s3')['status'], 'done')
        self.assertTrue((self.repo / 'nine.txt').exists())
        self.assertEqual(git(self.repo, 'rev-list', '--count', f'{self.start}..HEAD'), '2')

    def test_put_cannot_change_production(self):
        self.game.plans = [self.game.write('pillar.txt')]
        self.game.test_results = [PASS]
        self.run_job(self.service.start(self.pid, {}))
        project = self.studio.store.get(self.pid)
        edited = copy.deepcopy(project)
        edited['production']['scenes']['s1']['status'] = 'done'
        saved = self.studio.store.save(self.pid, edited, project['revision'])
        self.assertEqual(saved['production']['scenes']['s1']['status'], 'preview')


if __name__ == '__main__':
    unittest.main()
