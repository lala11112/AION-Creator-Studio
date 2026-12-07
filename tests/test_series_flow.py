"""A series without a game project: footage recorded on other computers arrives in a materials folder."""
import copy
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid, now

try:
    from ai_fixture import legacy_settings
except ImportError:  # run as tests.test_series_flow
    from tests.ai_fixture import legacy_settings

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
RECIPE = {'skeleton': 'try_fail', 'fun': {'laugh': 20, 'tension': 10, 'achieve': 20, 'empathy': 10, 'learn': 40},
          'principles': {'value_turn': 'mid'}, 'techniques': [], 'reason': '배우는 재미'}


def draft(*cuts, script='[민지]\n안녕하세요\n[해설]\n오늘은 엑셀이에요'):
    return {'flow': ['시작', '마무리'],
            'scenes': [{'title': '엑셀 첫걸음', 'mainFun': 'learn', 'techniques': [], 'script': script, 'cuts': list(cuts)}]}


class FakeAI:
    provider = 'codex'

    def __init__(self):
        self.prompts, self.draft = [], None

    def structured(self, prompt, progress=None, cancel=None, effort=None):
        self.prompts.append(prompt)
        if prompt.startswith('Suggest the next episode topics'):
            return {'topics': [{'title': f'주제 {i}', 'logline': f'줄거리 {i}', 'workload': 'small'} for i in range(4)]}
        if prompt.startswith('Draft the script'):
            return copy.deepcopy(self.draft)
        raise AssertionError(prompt[:40])

    def status(self):
        return {'available': True, 'capabilities': {'planning': True}}


class FakeMedia:
    ffmpeg = __file__
    config = {}

    def probe(self, path):
        return {'duration': 4.0, 'width': 1280, 'height': 720, 'audioStreams': []}


class FakeYouTube:
    def status(self):
        return {'connected': False, 'message': 'test transport'}


def put(path, age, data=b'x'):
    path.write_bytes(data)
    os.utime(path, (time.time() - age, time.time() - age))
    return path


class Base(unittest.TestCase):
    media = None

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.materials = self.root / '자료 (구글 드라이브)'
        self.materials.mkdir()
        self.ai = FakeAI()
        legacy_settings(self.root / 'data')  # an earlier user's settings: text by Codex (this fake), as before
        self.studio = Studio(self.root / 'data', ai=self.ai, media=self.media or FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.series = self.studio.series.create({'name': '수업 기록', 'description': '노트북에서 녹화한 엑셀 수업',
                                                 'creatorName': '민지', 'materialsPath': str(self.materials)})
        self.pid = self.studio.new_project('새 편', 'script')['id']

    def wait(self, job, status='succeeded'):
        for _ in range(1500):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                self.assertEqual(state['status'], status, state)
                return state
            time.sleep(.02)
        self.fail('job did not finish')

    def project(self):
        return self.studio.store.get(self.pid)

    def plan_episode(self, scenes):
        def setup(p):
            p['scenes'] = scenes
            p['episode'] = {**p['episode'], 'topic': {'id': 't', 'title': '엑셀', 'logline': '', 'workload': 'small'},
                            'recipe': RECIPE, 'confirmedAt': now()}
        self.studio.store.mutate(self.pid, setup)


class GeneralSeriesTest(Base):
    def setUp(self):
        super().setUp()
        put(self.materials / 'S1-L1.m4a', 5)
        put(self.materials / '교실.png', 10)
        put(self.materials / 'S1-C1 엑셀.mp4', 20)

    def test_new_episode_joins_the_active_series_and_keeps_it(self):
        project = self.project()
        self.assertEqual(project['seriesId'], self.series['id'])
        self.assertEqual(self.studio.store.list()[0]['seriesId'], self.series['id'])
        edited = {k: v for k, v in project.items() if k != 'seriesId'}
        saved = self.studio.store.save(self.pid, edited, project['revision'])
        self.assertEqual(saved['seriesId'], self.series['id'])  # a screen's save cannot move or drop it

    def test_overview_describes_a_series_without_game(self):
        context = self.studio.series_overview()['context']
        self.assertEqual(context['series']['name'], '수업 기록')
        self.assertFalse(context['series']['gameMode'])
        self.assertEqual(context['materials']['counts'], {'video': 1, 'image': 1, 'audio': 1})
        self.assertEqual(context['warnings'], [])

    def test_topic_prompt_speaks_of_recorded_footage(self):
        self.wait(self.studio.episode.start(self.pid, 'topic-suggest', {}))
        prompt = self.ai.prompts[-1]
        self.assertIn('records the footage on any computer', prompt)
        self.assertNotIn('soulslike', prompt)
        for text in ('수업 기록', '노트북에서 녹화한', 'S1-C1 엑셀.mp4'):
            self.assertIn(text, prompt)

    def test_draft_puts_matching_materials_on_cuts(self):
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '엑셀 첫걸음'})
        self.studio.episode.apply(self.pid, 'recipe-apply', {'recipe': RECIPE})
        # Newest first: m1 = 교실.png, m2 = S1-C1 엑셀.mp4 (the audio take is not cut material).
        self.ai.draft = draft({'source': 'screen', 'content': '엑셀 화면', 'camera': 'game', 'effects': [], 'material': 'm2'},
                              {'source': 'image', 'content': '교실 사진', 'camera': None, 'effects': [], 'material': 'm1'},
                              {'source': 'manual', 'content': '손으로 쓰는 장면', 'camera': None, 'effects': [], 'material': 'm9'})
        self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}))
        prompt = self.ai.prompts[-1]
        self.assertIn('[민지]', prompt)
        self.assertNotIn('[Claude]', prompt)
        self.assertIn('"id": "m2"', prompt)
        project = self.project()
        cuts = project['scenes'][0]['cuts']
        self.assertEqual([c['camera'] for c in cuts], [None, None, None])
        footage = project['footage']['cuts']
        self.assertEqual(Path(footage[cuts[0]['id']]['path']).name, 'S1-C1 엑셀.mp4')
        self.assertEqual((Path(footage[cuts[1]['id']]['path']).name, footage[cuts[1]['id']]['media']), ('교실.png', 'image'))
        self.assertNotIn(cuts[2]['id'], footage)  # an unknown material id is ignored, not a failed draft

    def test_game_cuts_are_refused_without_a_game(self):
        self.studio.episode.apply(self.pid, 'topic-apply', {'custom': '엑셀'})
        self.studio.episode.apply(self.pid, 'recipe-apply', {'recipe': RECIPE})
        self.ai.draft = draft({'source': 'dev', 'content': '게임 고치기', 'camera': None, 'effects': []})
        state = self.wait(self.studio.episode.start(self.pid, 'episode-draft', {}), 'failed')
        self.assertIn('화면 출처', state['error'])

    def test_board_is_a_shot_list_without_game_checks(self):
        cuts = [{'id': 'c1', 'source': 'screen', 'content': '엑셀 화면', 'camera': None, 'effects': []},
                {'id': 'c2', 'source': 'image', 'content': '교실 사진', 'camera': None, 'effects': []}]
        self.plan_episode([{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '엑셀', 'script': '[민지]\n안녕', 'cuts': cuts}])
        production = self.studio.episode.production(self.pid)
        self.assertEqual((production['readiness'], production['gameMode']), ([], False))
        mine = production['board']['mine']
        self.assertEqual([t['kind'] for t in mine], ['screen', 'image', 'record'])
        self.assertEqual([t.get('code') for t in mine], ['S1-C1', 'S1-C2', None])
        with self.assertRaises(Invalid):
            self.studio.build.start(self.pid, {})  # nothing to build: no game cuts in this series

    def test_my_lines_follow_the_series_creator(self):
        self.plan_episode([{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '엑셀',
                            'script': '[민지]\n첫 줄\n[해설]\n설명\n[민지]\n둘째 줄',
                            'cuts': [{'id': 'c1', 'source': 'screen', 'content': 'x', 'camera': None, 'effects': []}]}])
        lines = self.studio.voice.lines(self.pid)['lines']
        self.assertEqual([(l['speaker'], l['mine'], l['code']) for l in lines],
                         [('민지', True, 'S1-L1'), ('해설', False, None), ('민지', True, 'S1-L2')])

    def test_an_episode_keeps_its_own_series_context(self):
        other = self.studio.series.create({'name': '게임 시리즈', 'gameProjectPath': str(self.root / 'game')})
        self.assertEqual(self.studio.series.active()['id'], other['id'])
        self.assertEqual(self.studio.episode.context(self.project())['series']['name'], '수업 기록')
        self.assertTrue(self.studio.series_overview()['context']['series']['gameMode'])
        self.assertEqual(self.studio.new_project('다음', 'script')['seriesId'], other['id'])
        with self.assertRaises(Invalid):
            self.studio.new_project('없는 시리즈', 'script', 'nope')


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class GeneralSeriesMediaTest(Base):
    media = None

    def setUp(self):
        self.media = MediaEngine(ffmpeg=FFMPEG)
        super().setUp()
        self.clip = self.make('S1-C1 노트북 화면.mp4', ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30:duration=2', '-pix_fmt', 'yuv420p'])
        self.photo = self.make('교실 사진.png', ['-f', 'lavfi', '-i', 'testsrc=size=800x600:rate=1:duration=1', '-frames:v', '1'])
        self.take = self.make('S1-L1 민지.wav', ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=1'])
        cuts = [{'id': 'c1', 'source': 'screen', 'content': '엑셀 화면', 'camera': None, 'effects': []},
                {'id': 'c2', 'source': 'image', 'content': '교실 사진', 'camera': None, 'effects': []}]
        self.plan_episode([{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '엑셀',
                            'script': '[민지]\n첫 줄\n둘째 줄', 'cuts': cuts}])

    def make(self, name, args):
        path = self.materials / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', *args, str(path)], check=True, capture_output=True)
        return path

    def test_files_named_by_code_attach_themselves(self):
        result = self.wait(self.studio.materials.match(self.pid))['result']
        self.assertEqual(result, {'cuts': 1, 'lines': 1})
        project = self.project()
        self.assertEqual(project['footage']['cuts']['c1']['path'], str(self.clip))
        self.assertEqual(project['footage']['cuts']['c1']['via'], 'code')
        lines = self.studio.voice.lines(self.pid)['lines']
        self.assertEqual(lines[0]['voice']['source'], 'file')
        self.assertIsNone(lines[1]['voice'])
        with self.assertRaises(Invalid):
            self.studio.materials.match(self.pid)  # nothing named for what is still empty
        self.assertTrue(self.take.is_file())  # the take is copied into the project, the original stays

    def test_a_photo_cut_renders_into_the_episode(self):
        self.studio.footage.attach(self.pid, {'cutId': 'c1', 'path': str(self.clip)})
        project = self.studio.footage.attach(self.pid, {'cutId': 'c2', 'path': str(self.photo)})
        self.assertEqual((project['footage']['cuts']['c2']['media'], project['footage']['cuts']['c2']['duration']), ('image', None))
        self.studio.set_settings({'videoFinish': False})  # the plain video (the YouTube finish: tests/test_finish.py)
        state = self.wait(self.studio.assembly.start(self.pid, {}))
        info = self.studio.media.probe(self.studio.store.resolve_export(self.pid, state['result']['export']['id']))
        self.assertEqual((info['width'], info['height']), (1920, 1080))
        self.assertEqual(state['result']['missing'], {'voices': 2, 'cuts': 0})

    def test_attach_refuses_what_is_not_a_picture(self):
        note = self.materials / 'memo.txt'
        note.write_text('x', encoding='utf-8')
        for bad in (str(note), r'\\nas\share\S1-C1.mp4', 'relative.mp4', str(self.materials / 'missing.mp4')):
            with self.assertRaises(Invalid, msg=bad):
                self.studio.footage.attach(self.pid, {'cutId': 'c1', 'path': bad})
        with self.assertRaises(Invalid):
            self.studio.voice.attach_file(self.pid, {'key': 'nope', 'path': str(note)})
        self.studio.footage.attach(self.pid, {'cutId': 'c1', 'path': str(self.clip)})
        self.assertNotIn('c1', self.studio.footage.clear(self.pid, {'cutId': 'c1'})['footage']['cuts'])
        with self.assertRaises(Invalid):
            self.studio.footage.clear(self.pid, {'cutId': 'c1'})

    def test_listing_probes_lengths(self):
        items = {m['name']: m for m in self.studio.materials.series_items(self.series['id'])['items']}
        self.assertAlmostEqual(items['S1-C1 노트북 화면.mp4']['duration'], 2.0, delta=.1)
        self.assertIsNone(items['교실 사진.png']['duration'])
        self.assertAlmostEqual(items['S1-L1 민지.wav']['duration'], 1.0, delta=.1)


if __name__ == '__main__':
    unittest.main()
