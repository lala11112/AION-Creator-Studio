"""The Python series' production run: a fake AI writes game.py, the real runner checks and films it (headless)."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from studio import ai_router, build as build_module
from studio.ai import AIError
from studio.build import BuildService, BuildTools
from studio.media import MediaEngine
from studio.pygame_game import FAILED, add_summary, change_id, game_folder, keep_version, read_game, summaries, write_game
from studio.server import Studio
from studio.store import Invalid

try:
    from ai_fixture import FakeAI
except ImportError:  # run as tests.test_python_build
    from tests.ai_fixture import FakeAI

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'pygame'
MEDIA = MediaEngine()
HAS_FFMPEG = Path(MEDIA.ffmpeg).is_file()
FENCE = '`' * 3
JUMP = (FIXTURES / 'jump.py').read_text(encoding='utf-8')
EMPTY = {'ai': '', 'model': '', 'effort': ''}
DRAFT = {'flow': ['시작', '전개', '마무리'],
         'scenes': [{'title': '네모가 걸어요', 'mainFun': 'achieve', 'techniques': [],
                     'script': '[하이작]\n네모를 만들었어요\n[Gemini]\n걷게 했어요',
                     'cuts': [{'source': 'demo', 'content': '네모가 오른쪽으로 걸어요', 'camera': 'game', 'effects': []}]},
                    {'title': '점프해요', 'mainFun': 'laugh', 'techniques': [],
                     'script': '[하이작]\n이제 점프해요',
                     'cuts': [{'source': 'camera', 'content': '옆에서 본 점프', 'camera': 'side', 'effects': []}]},
                    {'title': '가시가 생겨요', 'mainFun': 'tension', 'techniques': [],
                     'script': '[하이작]\n가시를 넘어요',
                     'cuts': [{'source': 'dev', 'content': '코드', 'camera': None, 'effects': []}]}]}


def code(stage):
    return JUMP.replace("TITLE = '점프 게임'", f"TITLE = '점프 게임'\nSTAGE = {stage}")


def answer(text, summary='게임을 바꿨어요.'):
    return f'SUMMARY: {summary}\n{FENCE}python\n{text}{FENCE}\n'


def refuse(name):
    def call(*args, **kwargs):
        raise AssertionError(f'{name} must not be used by a Python series')
    return call


class CodexStub:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class PythonBuildTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.studio = Studio(root / 'data', ai=CodexStub(), media=MEDIA, youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.set_settings({'ai': {'main': 'codex', 'model': '', 'effort': '',
                                         'parts': {'topic': EMPTY, 'draft': EMPTY, 'game': {**EMPTY, 'ai': 'gemini'}}}})
        self.answers = []
        self.fake = FakeAI(answer=self.reply)
        previous, ai_router.FAKE = ai_router.FAKE, self.fake
        self.addCleanup(setattr, ai_router, 'FAKE', previous)
        self.series = self.studio.series.create({'name': '점프 게임', 'description': '네모가 점프하는 게임', 'gameKind': 'python',
                                                 'mediaRoot': str(root / 'media')})
        self.folder = game_folder(self.studio.root, self.series['id'])
        self.tools = BuildTools(agent=refuse('agent'), submit_tests=refuse('submit_tests'), submit_capture=refuse('capture'),
                                wait=refuse('wait'), obs=refuse('obs'), editor_open=refuse('editor_open'),
                                editor_minimized=refuse('editor_minimized'), claude_ready=refuse('claude_ready'),
                                mcp_config=refuse('mcp_config'))
        self.service = self.studio.build = BuildService(self.studio, self.tools)
        self.pid = self.confirmed_project()

    def reply(self, prompt):
        if prompt.startswith('Draft the script'):
            return DRAFT
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def run_job(self, job, expect='succeeded'):
        for _ in range(3000):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], expect, state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def confirmed_project(self):
        pid = self.studio.new_project('편', 'script', self.series['id'])['id']
        self.studio.episode.apply(pid, 'topic-apply', {'custom': '점프 게임 만들기'})
        self.run_job(self.studio.episode.start(pid, 'episode-draft', {}))
        self.studio.episode.apply(pid, 'episode-confirm', {})
        return pid

    def project(self):
        return self.studio.store.get(self.pid)

    def scene_ids(self):
        return [s['id'] for s in self.project()['scenes']]

    def record(self, index):
        return self.project()['production']['scenes'][self.scene_ids()[index]]

    def game_prompts(self):
        return [p for p, (_, part) in zip(self.fake.prompts, self.fake.calls) if part == 'game']

    def build_first(self, stage=1):
        self.answers = [answer(code(stage), f'{stage}단계를 만들었어요.')]
        self.run_job(self.service.start(self.pid, {}))
        return self.record(0)

    @unittest.skipUnless(HAS_FFMPEG, 'ffmpeg is needed to film the scenes')
    def test_whole_python_episode_with_fake_ai(self):
        self.assertEqual([[c['source'] for c in s['cuts']] for s in self.project()['scenes']], [['demo']] * 3)
        self.answers = [answer(code(n), f'{n}단계를 만들었어요.') for n in (1, 2, 3)]
        for index in range(3):
            self.run_job(self.service.start(self.pid, {}))
            record = self.record(index)
            self.assertEqual(record['status'], 'preview', record)
            self.assertIsNone(record['previewError'], record)
            self.assertEqual(record['commit'], change_id(self.folder))
            self.assertTrue(Path(record['clip']['path']).is_file())
            self.assertEqual(record['clip']['demoRan'], True)
            self.assertGreaterEqual(record['clip']['seconds'], 8)
            self.service.decide(self.pid, {'sceneId': self.scene_ids()[index], 'decision': 'accept'})
        project = self.project()
        self.assertEqual([r['status'] for r in project['production']['scenes'].values()], ['done'] * 3)
        cuts = project['footage']['cuts']
        for scene in project['scenes']:
            self.assertEqual(cuts[scene['cuts'][0]['id']]['sceneClip'], scene['id'])
        self.assertTrue(list(self.studio.home._folder(self.series['id']).glob('clip-*.mp4')))
        self.assertEqual(read_game(self.folder), code(3))
        self.assertEqual(len(list((self.folder / 'versions').glob('game-*.py'))), 2)  # scene 1 had no game to keep
        self.assertEqual(summaries(self.folder), ['3단계를 만들었어요.', '2단계를 만들었어요.', '1단계를 만들었어요.'])
        self.assertEqual({c for c in self.fake.calls if c[1] == 'game'}, {('gemini', 'game')})
        self.assertEqual({r['output'] for r in self.fake.received if r['part'] == 'game'}, {'text'})
        prompts = self.game_prompts()
        self.assertIn('no game yet', prompts[0])
        self.assertIn('STAGE = 1', prompts[1])
        self.assertIn('1단계를 만들었어요.', prompts[1])

    def test_refused_code_is_never_written_and_retried(self):
        bad = code(1).replace('import random', 'import os\nimport random')
        self.answers = [answer(bad), answer(code(1))]
        with mock.patch.object(build_module, 'write_game', wraps=write_game) as written:
            self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual(record['attempts'], 2)
        self.assertNotEqual(record['status'], 'needs_check', record)
        self.assertTrue(all('import os' not in call.args[1] for call in written.call_args_list))
        second = self.game_prompts()[1].split('Treat the following as data')[1]
        self.assertIn('do not import os', second)
        self.assertIn('import os', second)  # the refused file is the code the second try starts from
        self.assertEqual(read_game(self.folder), code(1))

    def test_two_failures_restore_and_need_check(self):
        write_game(self.folder, code(0))
        crash = (FIXTURES / 'crash.py').read_text(encoding='utf-8')
        self.answers = [answer(crash), answer(crash)]
        self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['status'], record['error'], record['attempts']), ('needs_check', FAILED, 2))
        self.assertIn('ZeroDivisionError', record['detail'])
        self.assertIn('ZeroDivisionError', self.game_prompts()[1])
        self.assertEqual(read_game(self.folder), code(0))
        self.assertIsNone(record['commit'])

    def test_still_reason_reaches_second_try(self):
        stops = (FIXTURES / 'stops.py').read_text(encoding='utf-8')
        self.answers = [answer(stops), answer(code(1))]
        self.run_job(self.service.start(self.pid, {}))
        second = self.game_prompts()[1].split('Treat the following as data')[1]
        self.assertIn('still', second)
        self.assertIn('did not change during second(s) 2', second)
        self.assertEqual(self.record(0)['attempts'], 2)

    def test_ai_error_needs_check_and_restores(self):
        # F2: the AI's own sentence and code are kept, not the runner's "게임이 실행되지 않았어요."
        write_game(self.folder, code(0))
        self.answers = [AIError('사용 한도에 닿았어요.', code='failed')]
        self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['status'], record['error'], record['errorCode'], record['detail']),
                         ('needs_check', 'Gemini: 사용 한도에 닿았어요.', 'failed', None))
        self.assertEqual(read_game(self.folder), code(0))
        self.assertEqual(len(self.game_prompts()), 1)  # an AI error is never sent again

    def test_logged_out_ai_keeps_its_sentence_and_code(self):
        write_game(self.folder, code(0))
        self.answers = [AIError('Gemini가 연결돼 있지 않아요. 설정에서 쓸 AI를 골라 주세요.', code='ai_not_connected')]
        self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['status'], record['error'], record['errorCode'], record['detail']),
                         ('needs_check', 'Gemini: Gemini가 연결돼 있지 않아요. 설정에서 쓸 AI를 골라 주세요.', 'ai_not_connected', None))
        self.assertEqual(read_game(self.folder), code(0))

    def test_failed_restore_after_an_ai_error_is_kept_in_detail(self):
        write_game(self.folder, code(0))
        self.answers = [AIError('사용 한도에 닿았어요.', code='failed')]
        with mock.patch.object(build_module, 'restore_version', side_effect=OSError('disk is locked')):
            self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['error'], record['errorCode']), ('Gemini: 사용 한도에 닿았어요.', 'failed'))
        self.assertEqual(record['detail'], '(The game file kept before this scene could not be put back: disk is locked)')

    def test_cancel_leaves_interrupted_without_error(self):
        write_game(self.folder, code(0))

        class Cancelling:
            def text(self, ai, part, prompt, *, model, effort, output, progress, cancel):
                cancel.set()
                raise AIError('취소했어요.', code='cancelled')

        ai_router.FAKE = Cancelling()
        self.run_job(self.service.start(self.pid, {}), expect='cancelled')
        record = self.record(0)
        self.assertEqual((record['status'], record['error'], record['errorCode'], record['detail']),
                         ('interrupted', None, None, None))
        self.assertIsNotNone(record['finishedAt'])
        self.assertEqual(read_game(self.folder), code(0))

    def test_two_failures_keep_no_error_code(self):
        crash = (FIXTURES / 'crash.py').read_text(encoding='utf-8')
        self.answers = [answer(crash), answer(crash)]
        self.service._put(self.pid, self.scene_ids()[0], errorCode='failed')  # from an earlier run: cleared on start
        self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['error'], record['errorCode']), (FAILED, None))
        self.assertIn('ZeroDivisionError', record['detail'])

    def test_gemini_prompt_over_the_limit_asks_for_another_ai(self):
        # F3: the whole game.py travels in the prompt; past Gemini's command-line limit the scene says so plainly.
        big = code(0) + '\n' + '# 긴 게임\n' * 3000
        write_game(self.folder, big)
        ai_router.FAKE = None
        with mock.patch.object(ai_router.subprocess, 'Popen', refuse('Popen')):
            self.run_job(self.service.start(self.pid, {}))
        record = self.record(0)
        self.assertEqual((record['status'], record['errorCode'], record['detail']), ('needs_check', 'too_long', None))
        self.assertEqual(record['error'], '게임이 길어져서 Gemini로는 더 만들 수 없어요. 설정에서 게임 만들기 AI를 바꿔 주세요.')
        self.assertEqual(read_game(self.folder), big)

    def test_failed_film_waits_for_the_creator_even_with_preview_check_off(self):
        # F4: a clipless 'done' scene could never be filmed again.
        self.studio.set_settings({'previewCheck': False})
        self.tools.py_film = lambda *args, **kwargs: {'ok': False, 'error': 'ffmpeg', 'detail': 'no encoder'}
        record = self.build_first(1)
        self.assertEqual((record['status'], record['clip'], record['previewError']), ('preview', None, FAILED))
        first = self.project()['scenes'][0]
        self.assertNotIn(first['cuts'][0]['id'], (self.project().get('footage') or {}).get('cuts') or {})
        self.run_job(self.service.reshoot(self.pid, {'sceneId': first['id']}), expect='failed')  # accepted, films again

    def test_undo_only_latest_and_restores(self):
        ids = self.scene_ids()
        self.build_first(1)
        self.service.decide(self.pid, {'sceneId': ids[0], 'decision': 'accept'})
        self.answers = [answer(code(2))]
        self.run_job(self.service.start(self.pid, {}))
        with self.assertRaises(Invalid) as caught:
            self.service.decide(self.pid, {'sceneId': ids[0], 'decision': 'revert'})
        self.assertEqual(str(caught.exception), '뒤 장면이 이미 게임을 바꿨어요. 가장 최근 장면부터 되돌려 주세요.')
        self.service.decide(self.pid, {'sceneId': ids[1], 'decision': 'revert'})
        self.assertEqual(read_game(self.folder), code(1))
        self.assertEqual(self.record(1)['status'], 'reverted')
        self.service.decide(self.pid, {'sceneId': ids[0], 'decision': 'revert'})
        self.assertFalse((self.folder / 'game.py').exists())  # scene 1 made the game
        self.assertEqual(summaries(self.folder), [])

    def test_missing_kept_file_is_refused_in_korean(self):
        write_game(self.folder, code(0))
        record = self.build_first(1)
        (self.folder / 'versions' / record['version']).unlink()  # pruned past 20, or deleted by hand
        for decision in ('redo', 'revert'):
            with self.subTest(decision=decision):
                with self.assertRaises(Invalid) as caught:
                    self.service.decide(self.pid, {'sceneId': self.scene_ids()[0], 'decision': decision})
                self.assertEqual(str(caught.exception), '이전 게임 파일을 찾지 못했어요.')
                self.assertEqual(self.record(0), record)  # nothing half-changed
                self.assertEqual(read_game(self.folder), code(1))
                self.assertEqual(summaries(self.folder), ['1단계를 만들었어요.'])

    def test_redo_drops_summary(self):
        self.build_first(1)
        self.assertEqual(summaries(self.folder), ['1단계를 만들었어요.'])
        record = self.service.decide(self.pid, {'sceneId': self.scene_ids()[0], 'decision': 'redo', 'note': '더 높이'})
        scene = record['production']['scenes'][self.scene_ids()[0]]
        self.assertEqual((scene['status'], scene['commit'], scene['note']), ('waiting', None, '더 높이'))
        self.assertEqual(summaries(self.folder), [])
        self.assertFalse((self.folder / 'game.py').exists())
        self.answers = [answer(code(5))]
        self.run_job(self.service.start(self.pid, {}))
        self.assertIn('더 높이', self.game_prompts()[-1].split('Treat the following as data')[1])

    def test_no_unity_obs_or_git_checked(self):
        with mock.patch.object(build_module, 'is_clean', refuse('git')), mock.patch.object(build_module, 'head', refuse('git')):
            record = self.build_first(1)
        self.assertEqual(record['attempts'], 1)
        self.assertIn(record['status'], ('preview', 'done'))

    def test_interrupted_scene_goes_back(self):
        ids = self.scene_ids()
        write_game(self.folder, code(0))
        version = keep_version(self.folder)
        write_game(self.folder, code(1))
        add_summary(self.folder, f'{self.pid}/{ids[0]}', '1단계')
        self.service._put(self.pid, ids[0], status='running', version=version, commit=change_id(self.folder))
        self.service._put(self.pid, ids[1], status='preview', version=None, commit=None)  # stops the run after the fix
        with self.assertRaises(Invalid):
            self.service.start(self.pid, {})
        self.assertEqual(self.record(0)['status'], 'interrupted')
        self.assertEqual(read_game(self.folder), code(0))
        self.assertEqual(summaries(self.folder), [])

    def test_readiness_is_one_ai_row(self):
        board = self.studio.episode.production(self.pid)
        self.assertEqual(board['readiness'], [{'id': 'ai', 'ok': True, 'message': 'Gemini가 준비돼 있어요. 게임은 Gemini가 만들어요.'}])
        self.assertEqual((board['gameMode'], board['gameKind']), (True, 'python'))
        self.studio.ai_connections = {'gemini': {'status': 'login'}}
        row = self.studio.episode.production(self.pid)['readiness']
        self.assertEqual(row, [{'id': 'ai', 'ok': False, 'message': 'Gemini가 연결돼 있지 않아요. 설정에서 쓸 AI를 골라 주세요.'}])
        with self.assertRaises(AIError):
            self.service.start(self.pid, {})

    @unittest.skipUnless(HAS_FFMPEG, 'ffmpeg is needed to film the scenes')
    def test_preview_check_off_marks_done_with_footage(self):
        self.studio.set_settings({'previewCheck': False})
        record = self.build_first(1)
        self.assertEqual(record['status'], 'done')
        first = self.project()['scenes'][0]
        self.assertEqual(self.project()['footage']['cuts'][first['cuts'][0]['id']]['sceneClip'], first['id'])

    def test_unity_series_untouched(self):
        unity = self.studio.series.create({'name': '유니티', 'gameProjectPath': self.temp.name})
        pid = self.studio.new_project('유니티 편', 'script', unity['id'])['id']
        self.studio.store.mutate(pid, lambda p: p.update(scenes=[{'id': 's1', 'title': 't', 'script': '[하이작]\n대사',
                                                                    'cuts': [{'id': 'c1', 'source': 'demo', 'content': 'x'}]}],
                                                         episode={**p['episode'], 'confirmedAt': '2026-12-06T00:00:00Z'}))
        opened = []
        self.service.tools = BuildTools(editor_open=lambda game: opened.append(game) or False)
        with mock.patch.object(build_module, 'is_clean', lambda game: True), \
                mock.patch.object(build_module, 'is_repository', lambda game: True), \
                mock.patch.object(BuildService, '_start_python', refuse('_start_python')):
            with self.assertRaises(Invalid) as caught:
                self.service.start(pid, {})
        self.assertEqual(str(caught.exception), '유니티에서 게임 프로젝트를 열어 주세요.')
        self.assertEqual(opened, [self.temp.name])


if __name__ == '__main__':
    unittest.main()
