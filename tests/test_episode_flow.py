import copy
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from studio import ai_router, episode as episode_module
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid
from studio.voice import voice_lines

try:
    from ai_fixture import FakeAI as FakeRouterAI, legacy_settings
except ImportError:  # run as tests.test_episode_flow
    from tests.ai_fixture import FakeAI as FakeRouterAI, legacy_settings

RECIPE = {'skeleton': 'try_fail', 'fun': {'laugh': 45, 'tension': 25, 'achieve': 20, 'empathy': 10, 'learn': 0},
          'principles': {'value_turn': 'strong'}, 'techniques': ['cold_open'], 'reason': '웃음 중심'}
DRAFT = {'flow': ['시작', '전개', '반전', '마무리'],
         'scenes': [{'title': '기둥 너머의 공격', 'mainFun': 'laugh', 'techniques': ['기대 배반'],
                     'script': '[하이작]\n이거 너무 쉬울까 봐 걱정이에요',
                     'cuts': [{'source': 'dev', 'content': '기둥 배치', 'camera': None, 'effects': []},
                              {'source': 'demo', 'content': '기둥 너머 공격에 맞음', 'camera': 'game', 'effects': []}]}]}


class FakeAI:
    provider = 'codex'

    def __init__(self):
        self.gate = None
        self.efforts = {}
        self.prompts = []
        self.broken = False

    def structured(self, prompt, progress=None, cancel=None, effort=None):
        self.efforts[prompt.split(' ', 2)[0] + ' ' + prompt.split(' ', 2)[1]] = effort
        self.prompts.append(prompt)
        if prompt.startswith('Suggest the next episode topics'):
            return {'topics': [{'title': f'주제 {i}', 'logline': f'줄거리 {i}', 'workload': 'small'} for i in range(4)]}
        if prompt.startswith('Recommend a story recipe'):
            return copy.deepcopy(RECIPE)
        if prompt.startswith('Draft the script'):
            if self.gate:
                self.gate.wait(5)
            if self.broken:
                raise Invalid('AI가 답하지 못했어요.')
            return copy.deepcopy(DRAFT)
        raise AssertionError(prompt[:40])

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


class EpisodeFlowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ai = FakeAI()
        legacy_settings(self.temp.name)
        self.studio = Studio(Path(self.temp.name), ai=self.ai, media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.pid = self.studio.new_project('편', 'script')['id']

    def wait(self, job, status='succeeded'):
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], status, state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def project(self):
        return self.studio.store.get(self.pid)

    def ready_to_draft(self):
        self.wait(self.studio.episode.start(self.pid, 'topic-suggest', {}))
        candidate = self.project()['episode']['topicCandidates'][0]
        self.studio.episode.apply(self.pid, 'topic-apply', {'candidateId': candidate['id']})
        self.studio.episode.apply(self.pid, 'recipe-apply', {'recipe': RECIPE})

    def test_quick_suggestions_use_lower_effort_than_the_draft(self):
        # Measured 2026-11-02: topic cards took 141 s at the Codex default (max) and 34 s at medium, same quality.
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'recipe-suggest', {}))
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.assertEqual(self.ai.efforts, {'Suggest the': 'medium', 'Recommend a': 'medium', 'Draft the': 'high'})

    def test_new_project_has_empty_episode(self):
        self.assertEqual(self.project()['episode'], {'topic': None, 'topicCandidates': [], 'recipe': None,
                                                     'recipeSuggestion': None, 'flow': [], 'confirmedAt': None})

    def test_topic_suggest_then_apply(self):
        self.wait(self.studio.episode.start(self.pid, 'topic-suggest', {}))
        candidates = self.project()['episode']['topicCandidates']
        self.assertEqual(len(candidates), 4)
        project = self.studio.episode.apply(self.pid, 'topic-apply', {'candidateId': candidates[2]['id']})
        self.assertEqual(project['episode']['topic']['title'], '주제 2')

    def test_custom_topic(self):
        project = self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '  기둥 때문에 맞는 편  '})
        self.assertEqual(project['episode']['topic']['title'], '기둥 때문에 맞는 편')
        self.assertTrue(project['episode']['topic']['custom'])
        for bad in ({'custom': ''}, {'custom': 'x' * 121}, {'candidateId': 'nope'}):
            with self.assertRaises(Invalid):
                self.studio.episode.apply(self.pid, 'topic-apply', bad)

    def test_recipe_suggest_requires_topic(self):
        with self.assertRaises(Invalid) as caught:
            self.studio.episode.start(self.pid, 'recipe-suggest', {})
        self.assertIn('주제', str(caught.exception))
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '기둥'})
        self.wait(self.studio.episode.start(self.pid, 'recipe-suggest', {}))
        self.assertEqual(self.project()['episode']['recipeSuggestion']['reason'], '웃음 중심')

    def test_recipe_apply_validates(self):
        bad = copy.deepcopy(RECIPE)
        bad['fun']['laugh'] = 44
        with self.assertRaises(Invalid):
            self.studio.episode.apply(self.pid, 'recipe-apply', {'recipe': bad})
        project = self.studio.episode.apply(self.pid, 'recipe-apply', {'recipe': RECIPE})
        self.assertEqual(project['episode']['recipe']['principles']['setup_payoff'], 'mid')

    def test_draft_replaces_only_with_flag(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        project = self.project()
        self.assertEqual(project['episode']['flow'], DRAFT['flow'])
        scene = project['scenes'][0]
        # A new draft of a Unity series: the app's own film of the build, then the one cut of the AI's that AION
        # films itself (the AI's own dev cut is dropped).
        self.assertEqual((scene['title'], scene['mainFun'], [c['source'] for c in scene['cuts']]),
                         ('기둥 너머의 공격', 'laugh', ['dev', 'demo']))
        self.assertTrue(scene['script'].startswith('[하이작]'))
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {})
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'replace': True}))
        self.assertNotEqual(self.project()['scenes'][0]['id'], scene['id'])

    def test_an_episode_named_by_the_flow_takes_its_topic_title(self):
        # Every episode was '새 편', so the list of earlier episodes could not tell them apart.
        pid = self.studio.new_project('새 편', 'script')['id']
        self.studio.episode.apply(pid, 'topic-apply', {'custom': '공격력 999'})
        self.assertEqual(self.studio.store.get(pid)['title'], '공격력 999')
        self.studio.episode.apply(pid, 'topic-apply', {'custom': '체력 1'})
        self.assertEqual(self.studio.store.get(pid)['title'], '체력 1')  # still named by the flow
        summary = next(p for p in self.studio.store.list() if p['id'] == pid)
        self.assertEqual(summary['episode'], {'topic': '체력 1', 'recipe': False, 'confirmed': False})
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '다른 주제'})
        self.assertEqual(self.studio.store.get(self.pid)['title'], '편')  # a title the user chose stays

    def test_redraft_waits_for_other_work_on_the_episode(self):
        # Review: a redraft during a production or voice job orphaned that job's results on scenes that no longer exist.
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.studio.jobs.submit('voice-tts', lambda progress, cancel: gate.wait(5), self.pid, 'voice')
        with self.assertRaisesRegex(Invalid, '다른 작업이 끝난 뒤'):
            self.studio.episode.start(self.pid, 'episode-draft', {'replace': True})

    def test_redraft_waits_for_an_undecided_preview(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        sid = self.project()['scenes'][0]['id']
        self.studio.store.mutate(self.pid, lambda p: p.update(production={'scenes': {sid: {'status': 'preview', 'commit': 'abc'}}}))
        with self.assertRaisesRegex(Invalid, '장면 영상을 먼저 정해'):
            self.studio.episode.start(self.pid, 'episode-draft', {'replace': True})

    def test_draft_conflict_when_topic_changed(self):
        self.ready_to_draft()
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {})
        time.sleep(.1)
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '다른 주제'})
        self.ai.gate.set()
        state = self.wait(job, 'failed')
        self.assertIn('바뀌', state['error'])
        self.assertEqual(self.project()['scenes'], [])

    def test_confirm_lists_missing(self):
        with self.assertRaises(Invalid) as caught:
            self.studio.episode.apply(self.pid, 'episode-confirm', {})
        self.assertIn('주제', str(caught.exception))
        self.assertIn('레시피', str(caught.exception))
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        project = self.studio.episode.apply(self.pid, 'episode-confirm', {})
        self.assertTrue(project['episode']['confirmedAt'])

    def test_put_keeps_cuts(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        project = self.project()
        edited = copy.deepcopy(project)
        edited['scenes'][0]['cuts'][0]['content'] = '기둥 두 개 배치'
        edited['episode'] = {'topic': None}
        saved = self.studio.store.save(self.pid, edited, project['revision'])
        self.assertEqual(saved['scenes'][0]['cuts'][0]['content'], '기둥 두 개 배치')
        self.assertIsNotNone(saved['episode']['topic'])
        edited = copy.deepcopy(saved)
        edited['scenes'][0]['cuts'][0]['source'] = 'video'
        with self.assertRaises(Invalid):
            self.studio.store.save(self.pid, edited, saved['revision'])

    def test_put_rejects_duplicate_cut_ids(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        project = self.project()
        edited = copy.deepcopy(project)
        edited['scenes'][0]['cuts'].append(copy.deepcopy(edited['scenes'][0]['cuts'][0]))
        with self.assertRaises(Invalid):
            self.studio.store.save(self.pid, edited, project['revision'])

    def test_scene_edit_after_confirm_needs_new_confirm(self):
        # Review finding: confirmedAt survived scene edits, so the board used scenes nobody confirmed.
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        project = self.studio.episode.apply(self.pid, 'episode-confirm', {})
        same = self.studio.store.save(self.pid, copy.deepcopy(project), project['revision'])
        self.assertTrue(same['episode']['confirmedAt'])
        edited = copy.deepcopy(same)
        edited['scenes'][0]['script'] += '\n한 줄 더'
        saved = self.studio.store.save(self.pid, edited, same['revision'])
        self.assertIsNone(saved['episode']['confirmedAt'])
        with self.assertRaises(Invalid):
            self.studio.episode.production(self.pid)

    def test_production_board_after_confirm(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        with self.assertRaises(Invalid):
            self.studio.episode.production(self.pid)
        self.studio.episode.apply(self.pid, 'episode-confirm', {})
        result = self.studio.episode.production(self.pid)
        self.assertEqual([t['kind'] for t in result['board']['scenes'][0]['tasks']],
                         ['implement', 'dev_record', 'capture', 'record'])  # a Unity scene opens on the film of its build
        self.assertEqual([r['id'] for r in result['readiness']], ['unity', 'obs', 'ai', 'git'])
        self.assertIsNone(result['job'])  # no production run in progress
        # No game project is set, so no editor can hold it open (a Unity MCP CLI named unity.exe must not count).
        self.assertFalse(result['readiness'][0]['ok'])

    def test_library_and_series_available(self):
        self.assertEqual(self.studio.episode.library()['presets'][0]['id'], 'variety')
        # A game folder and a style guide are optional now: leaving them out is not a warning.
        self.assertEqual(self.studio.episode.context()['warnings'], [])

    def test_draft_without_recipe_falls_back_to_achievement(self):
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '구르기로 적 공격 피하기'})
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        recipe = self.project()['episode']['recipe']
        self.assertEqual((recipe['presetId'], recipe['skeleton']), ('achievement', 'three_act'))
        self.assertEqual(recipe['fun'], {'laugh': 25, 'tension': 15, 'achieve': 40, 'empathy': 5, 'learn': 15})
        self.assertEqual(set(recipe['principles'].values()), {'mid'})
        self.assertEqual(recipe['techniques'], [])
        self.assertIn('"achieve": 40', self.ai.prompts[-1])

    def test_draft_without_recipe_inherits_series_mood(self):
        self.ready_to_draft()  # this episode has RECIPE
        other = self.studio.new_project('다음 편', 'script')['id']
        self.studio.episode.apply(other, 'topic-apply', {'custom': '패링'})
        self.wait(self.studio.episode.start(other, 'episode-draft', {}))
        recipe = self.studio.store.get(other)['episode']['recipe']
        self.assertEqual((recipe['skeleton'], recipe['fun']['laugh']), ('try_fail', 45))
        self.assertIn('"laugh": 45', self.ai.prompts[-1])

    def test_default_mood_is_not_saved_when_the_draft_is_refused(self):
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '기둥'})
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {'note': 'x' * 201})
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {'note': 7})
        self.assertIsNone(self.project()['episode']['recipe'])
        self.assertEqual(self.ai.prompts, [])

    def test_the_length_picked_sizes_the_draft_and_stays_with_the_episode(self):
        self.ready_to_draft()
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {'length': 'endless'})
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'length': 'long'}))
        self.assertIn('7 scenes', self.ai.prompts[-1])
        self.assertEqual(self.project()['episode']['length'], 'long')
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'note': '더 웃기게'}))
        self.assertIn('7 scenes', self.ai.prompts[-1])   # 다시 받기 keeps the length
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'length': 'short'}))
        self.assertIn('3 scenes', self.ai.prompts[-1])
        self.assertEqual(self.project()['episode']['length'], 'short')

    def test_note_reaches_the_draft_prompt(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'note': '  장면 둘만  '}))
        self.assertIn('"creatorWish": "장면 둘만"', self.ai.prompts[-1])

    def test_new_unity_draft_has_the_build_film_and_one_capture_cut_per_scene(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.assertEqual([[c['source'] for c in s['cuts']] for s in self.project()['scenes']], [['dev', 'demo']])

    def drafted(self):
        """A confirmed episode with scenes: what a redraft must not damage."""
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.studio.episode.apply(self.pid, 'episode-confirm', {})
        return self.project()

    def kept(self, project):
        return project['episode']['topic'], project['episode']['recipe'], project['scenes'], project['episode']['confirmedAt']

    def test_a_new_draft_clears_the_edited_lines_mark(self):
        before = self.drafted()
        self.studio.lines.edit(self.pid, {'op': 'change', 'key': voice_lines(before)[0]['key'], 'text': '내가 고친 말'})
        self.assertTrue(self.project()['episode']['linesEditedAt'])
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'replace': True}))
        self.assertFalse(self.project()['episode'].get('linesEditedAt'))
        self.assertNotIn('내가 고친 말', self.project()['scenes'][0]['script'])

    def test_redraft_carries_topic_until_arrival(self):
        before = self.drafted()
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': ' 패링으로 반격하기 '}})
        time.sleep(.1)
        self.assertEqual(self.kept(self.project()), self.kept(before))
        state = self.studio.episode.draft_state(self.pid)
        self.assertEqual((state['job']['id'], state['topic']), (job['id'], {'title': '패링으로 반격하기'}))
        self.ai.gate.set()
        self.wait(job)
        after = self.project()
        self.assertEqual(after['episode']['topic']['title'], '패링으로 반격하기')
        self.assertNotEqual(after['scenes'][0]['id'], before['scenes'][0]['id'])
        self.assertIsNone(after['episode']['confirmedAt'])
        self.assertIn('패링으로 반격하기', self.ai.prompts[-1])
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': None})

    def test_carried_topic_renames_an_episode_named_by_its_topic(self):
        pid = self.studio.new_project('새 편', 'script')['id']
        self.studio.episode.apply(pid, 'topic-apply', {'custom': '공격력 999'})
        self.wait(self.studio.episode.start(pid, 'episode-draft', {}))
        self.wait(self.studio.episode.start(pid, 'episode-draft', {'replace': True, 'topic': {'custom': '체력 1'}}))
        self.assertEqual(self.studio.store.get(pid)['title'], '체력 1')

    def test_carried_topic_dropped_when_draft_fails(self):
        before = self.drafted()
        self.ai.broken = True
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': '패링'}}), 'failed')
        self.assertEqual(self.kept(self.project()), self.kept(before))
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': 'AI가 답하지 못했어요.'})

    def test_carried_topic_dropped_when_cancelled(self):
        before = self.drafted()
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': '패링'}})
        time.sleep(.1)
        self.studio.jobs.cancel(job['id'])
        self.ai.gate.set()
        self.wait(job, 'cancelled')
        self.assertEqual(self.kept(self.project()), self.kept(before))
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': None})

    def test_carried_topic_dropped_when_refused(self):
        before = self.drafted()
        sid = before['scenes'][0]['id']
        self.studio.store.mutate(self.pid, lambda p: p.setdefault('production', {}).setdefault('scenes', {})
                                 .update({sid: {'status': 'preview'}}))
        before = self.project()
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': '패링'}})
        self.assertEqual(self.kept(self.project()), self.kept(before))
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': None})

    def test_carried_recipe_arrives_with_scenes(self):
        self.drafted()
        mood = {**copy.deepcopy(RECIPE), 'skeleton': 'three_act'}
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'recipe': mood})
        time.sleep(.1)
        self.assertEqual(self.project()['episode']['recipe']['skeleton'], 'try_fail')
        self.ai.gate.set()
        self.wait(job)
        self.assertEqual(self.project()['episode']['recipe']['skeleton'], 'three_act')
        self.assertIn('"skeleton": "three_act"', self.ai.prompts[-1])

    def test_bad_carried_values_are_refused_before_ai(self):
        self.drafted()
        calls = len(self.ai.prompts)
        for bad in ({'topic': {'custom': 'x' * 121}}, {'topic': {'candidateId': 'nope'}}, {'topic': '패링'},
                    {'recipe': {'skeleton': 'nope'}}):
            with self.assertRaises(Invalid):
                self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, **bad})
        self.assertEqual(len(self.ai.prompts), calls)
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': None})

    def test_draft_state_follows_a_first_draft_and_starts_nothing(self):
        self.ready_to_draft()
        calls = len(self.ai.prompts)
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': None})
        self.assertEqual((len(self.ai.prompts), self.studio.jobs.active_in_project(self.pid)), (calls, []))
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {})
        state = self.studio.episode.draft_state(self.pid)
        self.assertEqual((state['job']['id'], state['job']['kind'], state['topic']), (job['id'], 'episode-draft', None))
        self.ai.gate.set()
        self.wait(job)

    def test_a_topic_suggestion_is_not_a_draft_in_progress(self):
        self.studio.jobs.active_in_project = lambda pid: [{'id': 'j1', 'kind': 'topic-suggest', 'status': 'running'}]
        self.assertIsNone(self.studio.episode.draft_state(self.pid)['job'])

    def test_a_refused_second_redraft_keeps_the_first_ones_topic(self):
        self.drafted()
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': '패링'}})
        with self.assertRaises(Invalid):
            self.studio.episode.start(self.pid, 'episode-draft', {'replace': True, 'topic': {'custom': '다른 것'}})
        self.assertEqual(self.studio.episode.draft_state(self.pid)['topic'], {'title': '패링'})
        self.ai.gate.set()
        self.wait(job)
        self.assertEqual(self.project()['episode']['topic']['title'], '패링')

    def test_scenes_that_came_from_a_draft_are_marked(self):
        self.ready_to_draft()
        self.assertFalse(self.project()['episode'].get('draftedAt'))
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.assertTrue(self.project()['episode']['draftedAt'])

    def test_a_failed_draft_is_remembered_until_the_episode_changes(self):
        self.ready_to_draft()
        self.ai.broken = True
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}), 'failed')
        self.assertEqual(self.studio.episode.draft_state(self.pid), {'job': None, 'topic': None, 'error': 'AI가 답하지 못했어요.'})
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '다른 주제'})
        self.assertIsNone(self.studio.episode.draft_state(self.pid)['error'])

    def test_a_newer_draft_takes_the_place_of_a_failed_one(self):
        self.ready_to_draft()
        self.ai.broken = True
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}), 'failed')
        self.ai.broken, self.ai.gate = False, threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {})
        self.assertIsNone(self.studio.episode.draft_state(self.pid)['error'])
        self.ai.gate.set()
        self.wait(job)
        self.assertIsNone(self.studio.episode.draft_state(self.pid)['error'])

    def test_confirm_is_refused_while_a_draft_is_on_its_way(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.ai.gate = threading.Event()
        job = self.studio.episode.start(self.pid, 'episode-draft', {'replace': True})
        with self.assertRaises(Invalid) as caught:
            self.studio.episode.apply(self.pid, 'episode-confirm', {})
        self.assertIn('줄거리를 받는 중', str(caught.exception))
        self.assertIsNone(self.project()['episode']['confirmedAt'])
        self.ai.gate.set()
        self.wait(job)
        self.assertTrue(self.studio.episode.apply(self.pid, 'episode-confirm', {})['episode']['confirmedAt'])

    def choose_ai(self, main, **parts):
        empty = {'ai': '', 'model': '', 'effort': ''}
        self.studio.set_settings({'ai': {'main': main, 'model': '', 'effort': '',
                                         'parts': {p: {**empty, **parts.get(p, {})} for p in ai_router.PARTS}}})
        fake = FakeRouterAI(answer=lambda prompt: self.ai.structured(prompt))
        ai_router.FAKE = fake
        self.addCleanup(setattr, ai_router, 'FAKE', None)
        return fake

    def test_draft_runs_on_chosen_ai(self):
        fake = self.choose_ai('claude')
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.assertEqual(self.project()['scenes'][0]['title'], '기둥 너머의 공격')
        self.assertEqual(fake.calls, [('claude', 'topic'), ('claude', 'draft')])
        self.assertEqual([r['effort'] for r in fake.received], ['medium', 'high'])

    def test_draft_speaker_follows_game_ai(self):
        fake = self.choose_ai('claude', game={'ai': 'gemini'})
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.assertIn('"[Gemini]"', fake.prompts[-1])
        self.assertNotIn('[Claude]', fake.prompts[-1])

    def test_no_ai_chosen_refuses_before_any_job(self):
        self.choose_ai('')
        with self.assertRaises(Exception) as caught:
            self.studio.episode.start(self.pid, 'topic-suggest', {})
        self.assertEqual(getattr(caught.exception, 'code', None), 'ai_unset')
        self.assertEqual(self.studio.jobs.active_in_project(self.pid), [])

    def test_a_failed_ai_call_keeps_the_episode_and_names_the_ai(self):
        fake = self.choose_ai('gemini')
        self.ready_to_draft()
        before = self.project()
        from studio.ai import AIError
        fake.error = AIError('사용 한도에 닿았어요.')
        state = self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}), 'failed')
        self.assertEqual(state['errorCode'], 'failed')
        self.assertTrue(state['error'].startswith('Gemini: '), state['error'])
        self.assertEqual(self.project()['scenes'], before['scenes'])
        self.assertEqual(fake.calls, [('gemini', 'topic'), ('gemini', 'draft')])

    def test_readiness_ai_row(self):
        self.ready_to_draft()
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        self.studio.episode.apply(self.pid, 'episode-confirm', {})
        self.choose_ai('claude', game={'ai': 'codex'})
        rows = self.studio.episode.production(self.pid)['readiness']
        self.assertEqual([r['id'] for r in rows], ['unity', 'obs', 'ai', 'git'])
        self.assertEqual((rows[2]['ok'], rows[2]['message']), (False, ai_router.UNITY_ONLY))
        self.choose_ai('claude')
        rows = self.studio.episode.production(self.pid)['readiness']
        self.assertEqual((rows[2]['ok'], rows[2]['message']), (True, 'Claude Code가 준비돼 있어요. 게임은 Claude Code가 고쳐요.'))


START = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)


def took(seconds, status='done', hour=0):
    """A scene record that started `hour` hours after START and took `seconds`."""
    began = START + timedelta(hours=hour)
    return {'status': status, 'startedAt': began.isoformat(), 'finishedAt': (began + timedelta(seconds=seconds)).isoformat()}


class SceneTimeTest(unittest.TestCase):
    """How long scenes took on this PC, by game kind (decision 2 of the 12/7 review)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        (root / 'game').mkdir()
        self.studio = Studio(root / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.now = [1000.0]
        self.studio.episode.clock = lambda: self.now[0]
        # Unity readiness asks tasklist about OBS and Unity and git about the game folder: not this PC's state here.
        for name in ('process_running', 'unity_project_open'):
            patcher = mock.patch.object(episode_module, name, lambda *args: False)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.studio.episode.context = lambda project=None: {'game': {}, 'warnings': []}
        patcher = mock.patch('subprocess.Popen', side_effect=AssertionError('a real process was started'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.unity = self.studio.series.create({'name': '유니티', 'gameProjectPath': str(root / 'game')})['id']
        self.python = self.studio.series.create({'name': '점프', 'gameKind': 'python'})['id']

    def episode(self, series_id, **records):
        pid = self.studio.new_project('편', 'script', series_id)['id']

        def apply(project):
            project['scenes'] = [{**copy.deepcopy(DEFAULT_SCENE), 'id': sid, 'cuts': []} for sid in records]
            project['episode'] = {**project['episode'], 'confirmedAt': START.isoformat()}
            project['production'] = {'scenes': records}
        self.studio.store.mutate(pid, apply)
        return pid

    def test_no_finished_scene_gives_none(self):
        pid = self.episode(self.unity, s1=took(480, 'needs_check'), s2={'status': 'running', 'startedAt': START.isoformat()})
        self.assertIsNone(self.studio.episode.production(pid)['sceneTime'])
        python = self.episode(self.python)
        self.assertIsNone(self.studio.episode.production(python)['sceneTime'])

    def test_scenes_of_the_same_kind_count(self):
        pid = self.episode(self.unity, s1=took(480, 'preview'), s2=took(30000), s3=took(10), s4=took(700, 'needs_check'))
        self.episode(self.unity, s1=took(960, hour=1), s2={'status': 'done', 'startedAt': START.isoformat()})
        self.episode(self.python, s1=took(120), s2=took(200, 'preview'))
        expected = {'low': 480, 'high': 960, 'typical': 720, 'count': 2}
        self.assertEqual(self.studio.episode.production(pid)['sceneTime'], expected)
        python = self.episode(self.python)
        self.assertEqual(self.studio.episode.production(python)['sceneTime'], {'low': 120, 'high': 200, 'typical': 160, 'count': 2})

    def test_only_the_latest_ten_scenes(self):
        old = self.episode(self.unity, **{f'o{i}': took(3000, hour=i) for i in range(2)})
        self.episode(self.unity, **{f'n{i}': took(300 + 2 * i, hour=10 + i) for i in range(10)})
        self.assertEqual(self.studio.episode.production(old)['sceneTime'], {'low': 302, 'high': 316, 'typical': 309, 'count': 10})

    def test_kept_for_a_minute(self):
        # The board reads production every 4 seconds while it waits for Unity: no full read of every episode each time.
        pid = self.episode(self.unity, s1=took(480), s2=took(960))
        first = self.studio.episode.production(pid)['sceneTime']
        self.episode(self.unity, s1=took(600))
        self.now[0] += 59
        self.assertEqual(self.studio.episode.production(pid)['sceneTime'], first)
        self.now[0] += 2
        self.assertEqual(self.studio.episode.production(pid)['sceneTime']['count'], 3)


if __name__ == '__main__':
    unittest.main()
