"""What an episode needs before it is built (needs.py), the series' sounds (sounds.py), a cut's words and picture
(screens.py), and a series' AI defaults (series_store.py)."""
import tempfile
import time
import unittest
import wave
from pathlib import Path

from studio import ai_router, images, models3d, needs, paid, screens, sounds
from studio.fal import FalError
from studio.series_store import clean_series, settings_for, uses_fal
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid

try:
    from ai_fixture import legacy_settings
except ImportError:  # run as tests.test_needs
    from tests.ai_fixture import legacy_settings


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


class Connected:
    def status(self):
        return {'connected': True}


class FakeFal:
    """fal.ai's queue: every submit is counted, results are fixed per endpoint."""

    def __init__(self):
        self.submitted, self.downloads, self.fail_next = [], [], None

    def submit(self, endpoint, payload):
        if self.fail_next:
            error, self.fail_next = self.fail_next, None
            raise error
        self.submitted.append((endpoint, payload))
        return {'requestId': f'r{len(self.submitted)}', 'statusUrl': f'status:{endpoint}', 'responseUrl': f'result:{endpoint}',
                'cancelUrl': None, 'queuePosition': 0}

    def status(self, url):
        return {'status': 'COMPLETED'}

    def result(self, url):
        endpoint = url.split(':', 1)[1]
        if endpoint in images.MODELS:
            return {'images': [{'url': 'https://cdn/picture.png'}]}
        if endpoint in (sounds.SFX, sounds.MUSIC):
            return {'audio': {'url': 'https://cdn/sound.mp3'}}
        return {'game_glb': {'url': 'https://cdn/game.glb'}}

    def download(self, url, destination):
        self.downloads.append(url)
        Path(destination).write_bytes(b'file of ' + url.encode())
        return Path(destination)


class ScriptedAI:
    """The engine's AI stand-in (ai_router.FAKE): answers with what the test set."""

    def __init__(self):
        self.answer, self.prompts = {'items': []}, []

    def text(self, ai, part, prompt, **_):
        self.prompts.append(prompt)
        return self.answer

    def check(self, ai):
        return {'status': 'ready'}


def write_wav(path, seconds=.2):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b'\x00\x01' * int(8000 * seconds))


class SeriesDefaultsTests(unittest.TestCase):
    def test_a_series_keeps_its_ai_defaults_and_only_true_or_false(self):
        series = clean_series({'name': '네온', 'aiEdit': True, 'aiFinish': False, 'useFal': False})
        self.assertEqual((series['aiEdit'], series['aiFinish'], series['useFal']), (True, False, False))
        with self.assertRaises(Invalid):
            clean_series({'name': '네온', 'useFal': 'yes'})
        # None takes the answer back: the app's own settings decide again.
        self.assertNotIn('aiEdit', clean_series({'aiEdit': None}, series))

    def test_the_series_answer_wins_over_the_switches_in_the_settings(self):
        app = {'fxSound': False, 'fxScreen': False, 'videoFinish': True, 'videoBgm': True}
        self.assertEqual(settings_for(app, {'aiEdit': True, 'aiFinish': False}),
                         {'fxSound': True, 'fxScreen': True, 'videoFinish': False, 'videoBgm': True})
        self.assertEqual(settings_for(app, {'name': '옛 시리즈'}), app)       # never asked: as before
        self.assertEqual(settings_for(app, None), app)

    def test_a_series_never_asked_still_offers_fal(self):
        self.assertTrue(uses_fal({}))
        self.assertTrue(uses_fal({'useFal': True}))
        self.assertFalse(uses_fal({'useFal': False}))


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        legacy_settings(self.root / 'data')
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=FakeMedia(), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.fal = FakeFal()
        self.studio.fal.keys = Connected()
        self.studio.models3d = models3d.Models3D(self.studio, client=lambda: self.fal, poll=0)
        self.sounds = self.studio.sounds = sounds.Sounds(self.studio, client=lambda: self.fal, poll=0,
                                                         convert=self.convert)
        # The app's own sounds, as small as they can be.
        free = self.root / 'free'
        write_wav(free / 'sfx' / 'pop1.wav')
        (free / 'sfx' / 'library.json').write_text(
            '{"version": "t", "sounds": [{"id": "pop1", "file": "pop1.wav", "name": "뿅", "use": "나타날 때", "duration": 0.2}]}',
            encoding='utf-8')
        (free / 'bgm').mkdir()
        (free / 'bgm' / 'tense.m4a').write_bytes(b'm' * 2048)
        (free / 'bgm' / 'library.json').write_text(
            '{"version": "t", "tracks": [{"id": "tense", "file": "tense.m4a", "name": "긴장되는", "use": "위기", "duration": 43.9}]}',
            encoding='utf-8')
        self.sounds.sfx_folder, self.sounds.bgm_folder = free / 'sfx', free / 'bgm'
        self.game = self.root / 'game'
        (self.game / 'Assets').mkdir(parents=True)
        self.sid = self.studio.series.create({'name': '네온 로닌', 'gameProjectPath': str(self.game)})['id']

    @staticmethod
    def convert(source, folder):
        (folder / 'sound.ogg').write_bytes(b'ogg of ' + source.name.encode())
        return 'sound.ogg'

    def wait(self, job):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            current = self.studio.jobs.get(job['id'])
            if current['status'] not in ('queued', 'running'):
                return current
            time.sleep(.02)
        self.fail('the job did not end')


class SoundsTests(Base):
    def test_a_sound_is_one_paid_request_for_the_amount_shown(self):
        sound = self.sounds.add(self.sid, {'name': 'SwordHit', 'label': '칼 타격음', 'prompt': 'a sharp metal sword hit',
                                           'kind': 'sfx', 'seconds': 2})
        self.assertEqual(sounds.public(sound)['quoteUsd'], .01)            # two seconds at $0.002: a cent at least
        with self.assertRaises(Invalid):
            self.sounds.make(self.sid, sound['id'], {'confirmUsd': .5})
        self.assertEqual(self.fal.submitted, [])
        done = self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01}))
        self.assertEqual(done['status'], 'succeeded', done.get('error'))
        endpoint, payload = self.fal.submitted[0]
        self.assertEqual((endpoint, payload['text'], payload['duration_seconds']), (sounds.SFX, 'a sharp metal sword hit', 2.0))
        made = sounds.public(self.sounds.get(self.sid, sound['id']))
        self.assertEqual((made['status'], made['file'], made['usd'], made['quoteUsd']), ('ready', 'sound.mp3', .01, 0))
        with self.assertRaises(Invalid):                                   # a ready sound is never paid for again
            self.sounds.make(self.sid, sound['id'], {'confirmUsd': 0})
        self.assertEqual(len(self.fal.submitted), 1)

    def test_music_is_asked_for_by_its_length_and_without_singing(self):
        sound = self.sounds.add(self.sid, {'name': 'BossTheme', 'prompt': 'tense synthwave', 'kind': 'music', 'seconds': 30})
        self.assertEqual(sounds.price_usd(sound), .3)
        self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .3}))
        endpoint, payload = self.fal.submitted[0]
        self.assertEqual((endpoint, payload['music_length_ms'], payload['force_instrumental']), (sounds.MUSIC, 30000, True))

    def test_a_request_whose_answer_was_lost_is_not_sent_again(self):
        sound = self.sounds.add(self.sid, {'name': 'Hit', 'prompt': 'hit', 'kind': 'sfx'})
        self.fal.fail_next = FalError('연결이 끊겼어요.', uncertain=True)
        self.assertEqual(self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01}))['status'], 'failed')
        self.assertEqual(sounds.public(self.sounds.get(self.sid, sound['id']))['step'], 'submitting')
        with self.assertRaises(Invalid) as refused:
            self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01})
        self.assertEqual(str(refused.exception), paid.UNSURE)
        self.sounds.release(self.sid, sound['id'])                         # the creator checked fal.ai
        self.assertEqual(self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01}))['status'], 'succeeded')

    def test_a_refused_request_leaves_nothing_to_check(self):
        sound = self.sounds.add(self.sid, {'name': 'Hit', 'prompt': 'hit', 'kind': 'sfx'})
        self.fal.fail_next = FalError('잔액이 부족해요.')
        self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01}))
        self.assertEqual(sounds.public(self.sounds.get(self.sid, sound['id']))['step'], 'todo')

    def test_the_apps_own_sounds_cost_nothing_and_are_ready_at_once(self):
        hit = self.sounds.use_free(self.sid, {'name': 'Pop', 'label': '등장', 'kind': 'sfx', 'free': 'pop1'})
        bed = self.sounds.use_free(self.sid, {'name': 'Bed', 'kind': 'music', 'free': 'tense'})
        self.assertEqual((hit['status'], hit['file'], hit['source']), ('ready', 'sound.wav', 'free'))
        self.assertEqual((bed['status'], bed['file'], bed['loop']), ('ready', 'sound.ogg', True))   # M4A is not for Unity
        self.assertEqual(self.fal.submitted, [])
        with self.assertRaises(Invalid):
            self.sounds.use_free(self.sid, {'name': 'Other', 'kind': 'sfx', 'free': '../secret'})
        listing = self.sounds.listing(self.sid)
        self.assertEqual([entry['id'] for entry in listing['free']['sfx']], ['pop1'])
        self.assertEqual(self.sounds.free_path('music', 'tense').name, 'tense.m4a')

    def test_ready_sounds_go_into_the_game_once_and_the_builder_is_told(self):
        self.sounds.use_free(self.sid, {'name': 'Pop', 'label': '등장', 'kind': 'sfx', 'free': 'pop1'})
        self.sounds.add(self.sid, {'name': 'NotMade', 'prompt': 'x', 'kind': 'sfx'})
        first = self.sounds.place(self.sid, self.game)
        self.assertEqual(first, {'sounds': [{'name': 'Pop', 'path': 'Assets/Audio/Aion/Pop.wav'}], 'changed': True})
        self.assertTrue((self.game / 'Assets' / 'Audio' / 'Aion' / 'Pop.wav').is_file())
        self.assertFalse(self.sounds.place(self.sid, self.game)['changed'])
        from studio import gamekit
        words = gamekit.brief(self.studio, self.studio.series.get(self.sid), self.game)
        self.assertIn('Assets/Audio/Aion/Pop.wav «등장» — 효과음', words)
        self.assertNotIn('NotMade', words)

    def test_a_model_can_show_its_picture_before_its_mesh_is_paid_for(self):
        self.studio.models3d.add(self.sid, {'name': 'Drone', 'prompt': 'a red drone', 'kind': 'prop'})
        model = self.studio.models3d.listing(self.sid)['models'][0]
        done = self.wait(self.studio.models3d.make(self.sid, model['id'], {'confirmUsd': .05, 'only': 'image'}))
        self.assertEqual(done['status'], 'succeeded', done.get('error'))
        shown = self.studio.models3d.listing(self.sid)['models'][0]
        self.assertEqual((shown['status'], shown['steps']['image'], shown['usd'], shown['quoteUsd']), ('new', 'done', .05, .2))
        self.assertTrue(self.studio.models3d.concept_path(self.sid, model['id']).is_file())
        self.assertEqual([endpoint for endpoint, _ in self.fal.submitted], [models3d.IMAGE])
        with self.assertRaises(Invalid):                                   # the picture is not drawn, or paid for, twice
            self.studio.models3d.make(self.sid, model['id'], {'confirmUsd': .05, 'only': 'image'})
        self.wait(self.studio.models3d.make(self.sid, model['id'], {'confirmUsd': .2}))
        self.assertEqual(self.studio.models3d.listing(self.sid)['models'][0]['status'], 'ready')
        self.assertEqual([endpoint for endpoint, _ in self.fal.submitted], [models3d.IMAGE, models3d.PROP])


ANSWER = {'items': [
    {'kind': 'model', 'name': 'ScoutDrone', 'label': '정찰 드론', 'why': '2장면에서 적으로 나와요. 모델이 있으면 한눈에 적으로 보여요.',
     'look': 'a small red hovering scout drone with one glowing eye', 'scenes': [2, 9], 'modelKind': 'prop', 'height': .8},
    {'kind': 'sfx', 'name': 'SwordHit', 'label': '칼 타격음', 'why': '베는 순간에 소리가 나면 타격감이 살아요.',
     'look': 'a sharp metallic sword slash hitting metal', 'scenes': [2], 'seconds': 1, 'free': 'pop1'},
    {'kind': 'music', 'name': 'BattleBed', 'label': '전투 음악', 'why': '싸움이 이어지는 동안 긴장을 깔아 줘요.',
     'look': 'tense dark synthwave loop', 'scenes': [1, 2], 'seconds': 400, 'free': 'nothing-like-it'},
    {'kind': 'sfx', 'name': 'bad name', 'label': '이름이 틀림', 'why': '빠져요.', 'look': 'x'},
    {'kind': 'video', 'name': 'Clip', 'label': '모르는 종류', 'why': '빠져요.', 'look': 'x'},
]}


class EpisodeBase(Base):
    def setUp(self):
        super().setUp()
        self.ai = ScriptedAI()
        self.ai.answer = ANSWER
        ai_router.FAKE = self.ai
        self.addCleanup(setattr, ai_router, 'FAKE', None)
        self.studio.settings['ai'] = {'main': 'claude', 'parts': {}}
        self.pid = self.studio.new_project('드론을 베다', 'script', self.sid)['id']

        def scenes(project):
            project['scenes'] = [
                {**DEFAULT_SCENE, 'id': 's1', 'title': '로닌이 걸어 나온다', 'script': '[하이작]\n시작해요.',
                 'cuts': [{'id': 'c0', 'source': 'dev', 'content': '만드는 과정', 'camera': None, 'effects': []},
                          {'id': 'c1', 'source': 'demo', 'content': '로닌이 옥상을 걷는다', 'camera': 'side', 'effects': []}]},
                {**DEFAULT_SCENE, 'id': 's2', 'title': '드론을 벤다', 'script': '[하이작]\n베어요.',
                 'cuts': [{'id': 'c2', 'source': 'demo', 'content': '드론 세 대를 벤다', 'camera': None, 'effects': []}]}]
            project['episode']['topic'] = {'id': 't', 'title': '드론을 베다', 'logline': '', 'workload': None}
        self.studio.store.mutate(self.pid, scenes)


class NeedsTests(EpisodeBase):
    def suggest(self):
        done = self.wait(self.studio.needs.start(self.pid))
        self.assertEqual(done['status'], 'succeeded', done.get('error'))
        return self.studio.store.get(self.pid)['episode']['needs']['items']

    def item(self, name):
        return next(i for i in self.studio.store.get(self.pid)['episode']['needs']['items'] if i['name'] == name)

    def test_the_ai_lists_what_the_scenes_need_with_a_reason_and_nothing_is_decided_yet(self):
        items = self.suggest()
        self.assertEqual([(i['kind'], i['name'], i['choice']) for i in items],
                         [('model', 'ScoutDrone', None), ('sfx', 'SwordHit', None), ('music', 'BattleBed', None)])
        drone, hit, bed = items
        self.assertEqual((drone['modelKind'], drone['height'], drone['scenes']), ('prop', .8, [2]))    # scene 9 is no scene
        self.assertEqual((hit['free'], hit['seconds']), ('pop1', 1.0))
        self.assertEqual((bed['free'], bed['seconds']), (None, 120.0))      # an unknown free id is dropped, the length kept in range
        self.assertIn('보여요', drone['why'])
        asked = self.ai.prompts[-1]
        self.assertIn('드론 세 대를 벤다', asked)
        self.assertNotIn('만드는 과정', asked)                               # the film of the AI at work needs nothing
        self.assertIn('"pop1"', asked)
        self.assertEqual(self.fal.submitted, [])
        self.assertEqual(self.studio.models3d.listing(self.sid)['models'], [])

    def test_what_the_series_already_has_is_not_listed_again(self):
        self.sounds.use_free(self.sid, {'name': 'SwordHit', 'kind': 'sfx', 'free': 'pop1'})
        self.assertNotIn('SwordHit', [i['name'] for i in self.suggest()])
        self.assertIn('"SwordHit"', self.ai.prompts[-1])

    def test_only_a_unity_series_is_asked(self):
        plain = self.studio.series.create({'name': '브이로그'})['id']
        pid = self.studio.new_project('첫 편', 'script', plain)['id']
        with self.assertRaises(Invalid) as refused:
            self.studio.needs.start(pid)
        self.assertEqual(str(refused.exception), needs.ONLY_UNITY)

    def test_choosing_to_make_puts_it_in_the_series_list_and_pays_nothing(self):
        self.suggest()
        project = self.studio.needs.choose(self.pid, {'id': self.item('ScoutDrone')['id'], 'choice': 'make'})
        drone = next(i for i in project['episode']['needs']['items'] if i['name'] == 'ScoutDrone')
        model = self.studio.models3d.listing(self.sid)['models'][0]
        self.assertEqual((drone['choice'], drone['refId']), ('make', model['id']))
        self.assertEqual((model['name'], model['kind'], model['height'], model['status'], model['quoteUsd']),
                         ('ScoutDrone', 'prop', .8, 'new', .25))
        self.studio.needs.choose(self.pid, {'id': self.item('SwordHit')['id'], 'choice': 'make'})
        sound = self.sounds.listing(self.sid)['sounds'][0]
        self.assertEqual((sound['name'], sound['source'], sound['status'], sound['quoteUsd']), ('SwordHit', 'fal', 'new', .01))
        self.assertEqual(self.fal.submitted, [])

    def test_going_without_uses_a_free_sound_and_a_changed_mind_swaps_it(self):
        self.suggest()
        hit = self.item('SwordHit')
        self.studio.needs.choose(self.pid, {'id': hit['id'], 'choice': 'basic'})
        sound = self.sounds.listing(self.sid)['sounds'][0]
        self.assertEqual((sound['source'], sound['free'], sound['status']), ('free', 'pop1', 'ready'))
        self.studio.needs.choose(self.pid, {'id': hit['id'], 'choice': 'make'})      # the free one gives its name back
        sound = self.sounds.listing(self.sid)['sounds'][0]
        self.assertEqual((sound['source'], sound['status']), ('fal', 'new'))
        self.wait(self.sounds.make(self.sid, sound['id'], {'confirmUsd': .01}))
        with self.assertRaises(Invalid):                                              # what was paid for is used
            self.studio.needs.choose(self.pid, {'id': hit['id'], 'choice': 'basic'})
        # Music with no stand-in named takes the track that suits the episode.
        self.studio.needs.choose(self.pid, {'id': self.item('BattleBed')['id'], 'choice': 'basic'})
        bed = next(s for s in self.sounds.listing(self.sid)['sounds'] if s['name'] == 'BattleBed')
        self.assertEqual((bed['source'], bed['free']), ('free', 'tense'))

    def test_deciding_sends_what_was_left_open_the_free_way_and_tells_the_builder(self):
        self.suggest()
        project = self.studio.needs.decide(self.pid)
        chosen = {i['name']: i['choice'] for i in project['episode']['needs']['items']}
        self.assertEqual(chosen, {'ScoutDrone': 'basic', 'SwordHit': 'basic', 'BattleBed': 'basic'})
        self.assertTrue(project['episode']['needs']['decidedAt'])
        self.sounds.place(self.sid, self.game)
        words = self.studio.needs.brief(project, self.game)
        self.assertIn('«정찰 드론»: 3D 모델을 구하지 않기로 했다. 유니티 기본 도형', words)
        self.assertIn('a small red hovering scout drone', words)
        self.assertIn('«칼 타격음»: 소리 Assets/Audio/Aion/SwordHit.wav을 쓴다 (효과음).', words)
        self.assertIn('«전투 음악»: 소리 Assets/Audio/Aion/BattleBed.ogg을 쓴다 (배경 음악, 반복 재생).', words)
        self.assertEqual(self.fal.submitted, [])

    def test_a_series_that_does_not_use_fal_starts_with_everything_free(self):
        self.studio.series.update(self.sid, {'useFal': False})
        self.assertEqual({i['choice'] for i in self.suggest()}, {'basic'})

    def test_a_made_model_is_named_to_the_builder_once_it_is_in_the_game(self):
        self.suggest()
        self.studio.needs.choose(self.pid, {'id': self.item('ScoutDrone')['id'], 'choice': 'make'})
        model = self.studio.models3d.listing(self.sid)['models'][0]
        project = self.studio.store.get(self.pid)
        self.assertIn('기본 도형', self.studio.needs.brief(project, self.game))           # chosen, not made: shapes
        self.wait(self.studio.models3d.make(self.sid, model['id'], {'confirmUsd': .25}))
        (self.game / 'Packages').mkdir()
        (self.game / 'Packages' / 'manifest.json').write_text('{"dependencies": {}}', encoding='utf-8')
        self.studio.models3d.place(self.sid, self.game)
        self.assertIn('«정찰 드론»: 3D 모델 Assets/Models3D/ScoutDrone/ScoutDrone.prefab을 쓴다.',
                      self.studio.needs.brief(project, self.game))

    def test_an_episode_with_no_list_adds_nothing_to_the_work_order(self):
        self.assertEqual(self.studio.needs.brief(self.studio.store.get(self.pid), self.game), '')


class ScreenTests(EpisodeBase):
    def setUp(self):
        super().setUp()
        self.screens = self.studio.screens = screens.ScreenService(self.studio, client=lambda: self.fal, poll=0)

    def cut(self, cut_id):
        return screens.find_cut(self.studio.store.get(self.pid), cut_id)[1]

    def test_a_cuts_words_and_camera_change_and_the_episode_stays_confirmed(self):
        self.studio.store.mutate(self.pid, lambda p: p['episode'].update(confirmedAt='2026-12-09T00:00:00+00:00'))
        project = self.screens.edit(self.pid, {'cutId': 'c1', 'content': '  로닌이   네온 간판 앞을 걷는다 ', 'camera': 'closeup'})
        self.assertEqual((self.cut('c1')['content'], self.cut('c1')['camera']), ('로닌이 네온 간판 앞을 걷는다', 'closeup'))
        self.assertTrue(project['episode']['confirmedAt'])
        self.assertTrue(project['episode']['linesEditedAt'])
        for bad in ({'cutId': 'c1', 'content': ''}, {'cutId': 'c1', 'content': '가' * 301},
                    {'cutId': 'c1', 'content': '걷는다', 'camera': 'drone'}, {'cutId': 'nope', 'content': '걷는다'}):
            with self.assertRaises(Invalid):
                self.screens.edit(self.pid, bad)

    def test_the_film_of_the_ai_at_work_has_no_words_to_change(self):
        with self.assertRaises(Invalid) as refused:
            self.screens.edit(self.pid, {'cutId': 'c0', 'content': '다른 내용'})
        self.assertEqual(str(refused.exception), screens.AUTO_CUT)

    def test_a_picture_of_a_cut_is_one_paid_request_drawn_from_its_words(self):
        with self.assertRaises(Invalid):
            self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': 0})
        done = self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05}))
        self.assertEqual(done['status'], 'succeeded', done.get('error'))
        endpoint, payload = self.fal.submitted[0]
        self.assertEqual((endpoint, payload['aspect_ratio']), (models3d.IMAGE, '16:9'))
        self.assertIn('드론 세 대를 벤다', payload['prompt'])
        record = self.studio.store.get(self.pid)['sketches']['c2']
        self.assertEqual((record['request']['state'], record['content']), ('done', '드론 세 대를 벤다'))
        self.assertTrue(self.screens.path(self.pid, 'c2').is_file())
        # Changed words leave the old picture, which still says what it was drawn from.
        self.screens.edit(self.pid, {'cutId': 'c2', 'content': '드론 다섯 대를 벤다'})
        self.assertEqual(self.studio.store.get(self.pid)['sketches']['c2']['content'], '드론 세 대를 벤다')
        self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05}))    # a new picture is a new request
        self.assertEqual(len(self.fal.submitted), 2)
        self.assertEqual(self.studio.store.get(self.pid)['sketches']['c2']['content'], '드론 다섯 대를 벤다')

    def test_a_picture_of_a_cut_is_drawn_by_the_picture_model_in_the_settings(self):
        self.studio.set_settings({'provider': 'codex', 'imageModel': 'fal-ai/nano-banana-pro'})
        with self.assertRaises(Invalid):
            self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05})
        self.assertEqual(self.fal.submitted, [])
        self.assertEqual(self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .15}))['status'], 'succeeded')
        endpoint, payload = self.fal.submitted[0]
        self.assertEqual((endpoint, payload['aspect_ratio'], payload['resolution']), ('fal-ai/nano-banana-pro', '16:9', '1K'))
        record = self.studio.store.get(self.pid)['sketches']['c2']['request']
        self.assertEqual((record['endpoint'], record['usd']), ('fal-ai/nano-banana-pro', .15))
        self.studio.set_settings({'provider': 'codex', 'imageModel': 'openai/gpt-image-2.6/flare/text-to-image'})
        self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05}))
        endpoint, payload = self.fal.submitted[1]
        self.assertEqual((endpoint, payload['image_size'], payload['quality']),
                         ('openai/gpt-image-2.6/flare/text-to-image', {'width': 1536, 'height': 864}, 'high'))
        self.assertNotIn('aspect_ratio', payload)

    def test_a_lost_answer_is_not_paid_for_twice(self):
        self.fal.fail_next = FalError('연결이 끊겼어요.', uncertain=True)
        self.assertEqual(self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05}))['status'], 'failed')
        with self.assertRaises(Invalid) as refused:
            self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05})
        self.assertEqual(str(refused.exception), paid.UNSURE)
        self.screens.release(self.pid, {'cutId': 'c2'})
        self.assertEqual(self.wait(self.screens.sketch(self.pid, {'cutId': 'c2', 'confirmUsd': .05}))['status'], 'succeeded')


if __name__ == '__main__':
    unittest.main()
