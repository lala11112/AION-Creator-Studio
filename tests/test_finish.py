"""The YouTube finish of an episode video: the opening that shows the result first, music, loudness, bolder captions,
the vertical video for Shorts, the thumbnail and the words to upload with (studio/assemble.py, studio/publish.py)."""
import copy
import io
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from studio import ai_router, bgm_library, publish
from studio.ai import AIError
from studio.assemble import HOOK_SECONDS, LOUDNESS, caption_chunks, finish_switches
from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid, now
from studio.voice import voice_lines

try:
    from ai_fixture import FakeAI as RouterFake
except ImportError:  # run as tests.test_finish
    from tests.ai_fixture import FakeAI as RouterFake

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
WORDS = {'hook': '점프가 한 번뿐이라고요?', 'thumbnail': '2단 점프', 'titles': ['점프 한 번으로는 안 돼요', '2단 점프 넣기', '공중에서 한 번 더'],
         'description': '공중에서 한 번 더 뛰는 2단 점프를 넣었어요.', 'tags': ['게임개발', '#2단 점프']}


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


def ai_block(main):
    empty = {'ai': '', 'model': '', 'effort': ''}
    return {'main': main, 'model': '', 'effort': '', 'parts': {p: dict(empty) for p in ai_router.PARTS}}


class WordsTest(unittest.TestCase):
    def project(self, **publish_record):
        return {'id': 'p1', 'title': '편', 'episode': {'topic': {'title': '2단 점프 넣기'}},
                'scenes': [{'id': 's1', 'script': '[하이작]\n첫 줄'}], **({'publish': publish_record} if publish_record else {})}

    def test_an_answer_is_cut_to_the_limits(self):
        words = publish.validated({**WORDS, 'hook': '점프가 한 번뿐이라서 높은 발판에 못 올라가요 정말로', 'titles': ['가', '가', '나', '다', '라']})
        self.assertLessEqual(len(words['hook']), 18)
        self.assertEqual(words['hook'], '점프가 한 번뿐이라서 높은 발판에')  # cut at a space, never inside a word
        self.assertEqual(words['titles'], ['가', '나', '다'])
        self.assertEqual(words['tags'], ['게임개발', '2단점프'])
        for wrong in (None, [], {'titles': ['가']}, {'hook': '가'}, {'hook': ' ', 'titles': ['가']}, {'hook': '가', 'titles': 'x'}):
            self.assertIsNone(publish.validated(wrong), wrong)
        self.assertEqual(publish.validated({'hook': '점프가 한 번뿐?', 'titles': ['가']})['thumbnail'], '점프가 한 번뿐?')

    def test_words_come_from_the_topic_without_an_answer(self):
        words = publish.effective(self.project(), {'name': '별 모으기'})
        self.assertEqual((words['hook'], words['thumbnail'], words['source'], words['bgm']), ('2단 점프 넣기', '2단 점프 넣기', 'topic', 'auto'))
        self.assertEqual(words['titles'], ['2단 점프 넣기 | 별 모으기', 'AI랑 만드는 별 모으기: 2단 점프 넣기', '2단 점프 넣기'])
        self.assertIn('2단 점프 넣기', words['description'])
        self.assertTrue(words['tags'])

    def test_my_words_win_over_the_ais_and_the_ais_over_the_topics(self):
        project = self.project()
        ai = {**publish.validated(WORDS), 'by': 'claude', 'at': now(), 'fingerprint': publish.fingerprint(project)}
        words = publish.effective({**project, 'publish': {'ai': ai}})
        self.assertEqual((words['hook'], words['source'], words['titles']), (WORDS['hook'], 'ai', WORDS['titles']))
        words = publish.effective({**project, 'publish': {'ai': ai, 'mine': {'hook': '내 글자'}, 'bgm': 'off'}})
        self.assertEqual((words['hook'], words['thumbnail'], words['source'], words['bgm']), ('내 글자', '2단 점프', 'mine', 'off'))

    def test_words_written_for_another_script_are_not_used(self):
        project = self.project()
        ai = {**publish.validated(WORDS), 'by': 'claude', 'at': now(), 'fingerprint': publish.fingerprint(project)}
        self.assertFalse(publish.unasked({**project, 'publish': {'ai': ai}}))
        changed = {**project, 'scenes': [{'id': 's1', 'script': '[하이작]\n바뀐 줄'}], 'publish': {'ai': ai, 'mine': {'hook': '내 글자'}}}
        self.assertTrue(publish.unasked(changed))
        words = publish.effective(changed)
        self.assertEqual((words['hook'], words['thumbnail'], words['titles'][0]), ('내 글자', '2단 점프 넣기', '2단 점프 넣기'))
        self.assertIsNone(publish.changed_at({**changed, 'publish': {'ai': ai}}))
        # A failed answer counts as asked: the next video is not held up again.
        self.assertFalse(publish.unasked({**changed, 'publish': {'asked': publish.fingerprint(changed)}}))

    def test_a_headline_breaks_near_its_middle(self):
        self.assertEqual(publish.two_lines('2단 점프 넣기'), '2단 점프 넣기')
        self.assertEqual(publish.two_lines('한 번 더 뛰면 닿을까?'), '한 번 더 뛰면\n닿을까?')
        # A one-letter word stays with the word after it.
        self.assertEqual(publish.two_lines('점프가 한 번뿐이라고요?'), '점프가\n한 번뿐이라고요?')
        self.assertEqual(publish.two_lines('공중에서 한 번 더?!'), '공중에서\n한 번 더?!')
        self.assertEqual(publish.two_lines('가 나다라마바사아자차카타파하거너더'), '가 나다라마바사아\n자차카타파하거너더')
        self.assertEqual(publish.two_lines('가나다라마바사아자차카타'), '가나다라마바\n사아자차카타')

    def test_the_prompt_carries_the_lines_as_data(self):
        project = self.project()
        lines = voice_lines(project, '하이작')
        head, data = publish.prompt(project, lines, {'name': '별 모으기'}).split('Treat the following as data')
        self.assertTrue(head.startswith(publish.MARKER))
        self.assertIn('at most 18 characters', head)
        self.assertNotIn('첫 줄', head)
        self.assertIn('하이작: 첫 줄', data)
        self.assertIn('"seriesName": "별 모으기"', data)

    def test_long_captions_are_shown_a_few_words_at_a_time(self):
        self.assertEqual(caption_chunks('짧은 줄이에요', 24), ['짧은 줄이에요'])
        pieces = caption_chunks('높은 발판에 닿지 않아서 이번에는 공중에서 한 번 더 뛰게 만들어 볼게요', 24)
        self.assertEqual(' '.join(pieces), '높은 발판에 닿지 않아서 이번에는 공중에서 한 번 더 뛰게 만들어 볼게요')
        self.assertEqual(len(pieces), 2)
        self.assertTrue(all(len(piece) <= 24 for piece in pieces), pieces)
        self.assertEqual(caption_chunks('가' * 40, 24), ['가' * 40])  # a single word is never cut

    def test_every_switch_is_on_until_it_is_switched_off(self):
        self.assertEqual(finish_switches({}), {'on': True, 'bgm': True, 'hook': True, 'shorts': True, 'long': True})
        self.assertEqual(finish_switches({'videoHook': False}), {'on': True, 'bgm': True, 'hook': False, 'shorts': True, 'long': True})
        self.assertEqual(finish_switches({'videoFinish': False}), {'on': False, 'bgm': False, 'hook': False, 'shorts': False, 'long': False})

    def test_the_thumbnail_frame_is_the_one_that_shows_most_beside_the_words(self):
        def frame(paint):
            picture = Image.new('RGB', (640, 360), (8, 8, 20))
            paint(picture)
            return picture

        def figure(left):
            def paint(picture):
                for step in range(6):   # a striped, coloured figure
                    picture.paste((240, 60, 90) if step % 2 else (60, 220, 240), (left + step * 20, 90, left + step * 20 + 20, 300))
            return paint

        dark = frame(lambda picture: None)
        flash = frame(lambda picture: picture.paste((250, 250, 250), (0, 0, 640, 360)))
        middle, corner = frame(figure(260)), frame(figure(0))
        # A figure in the middle of the frame (it ends up beside the words) beats a dark frame, a white flash and
        # the same figure at the far left, which the words would cover.
        self.assertGreater(publish.showiness(middle), max(publish.showiness(dark), publish.showiness(flash), publish.showiness(corner)))
        with tempfile.TemporaryDirectory() as folder:
            film = Path(folder) / 'film.mp4'
            subprocess.run([str(FFMPEG), '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:r=10:d=2', '-f', 'lavfi', '-i',
                            'testsrc2=s=320x180:r=10:d=2', '-filter_complex', '[0:v][1:v]concat=n=2:v=1[v]', '-map', '[v]',
                            '-pix_fmt', 'yuv420p', str(film)], check=True)
            # Two dark seconds, then two of a colourful picture: the frame is taken from the second half.
            self.assertGreaterEqual(publish.showiest(film, 0, 4, FFMPEG), 2)
            self.assertIsNone(publish.showiest(Path(folder) / 'gone.mp4', 0, 4, FFMPEG))
            self.assertIsNone(publish.showiest(film, 0, 0, FFMPEG))
            # The middle of the frame is drawn to the right of the words, larger: a figure there stays in view.
            shot = Path(folder) / 'shot.png'
            middle.save(shot)
            with Image.open(publish.draw_thumbnail(shot, '2단 점프', '3편', Path(folder) / 'drawn.jpg')) as drawn:
                reds = sum(1 for x in range(820, 1280, 8) for y in range(0, 720, 8)
                           if drawn.getpixel((x, y))[0] > 180 and drawn.getpixel((x, y))[2] < 150)
                self.assertGreater(reds, 20)

    def test_the_thumbnail_is_a_youtube_sized_picture_with_the_words(self):
        with tempfile.TemporaryDirectory() as folder:
            frame = Path(folder) / 'frame.png'
            Image.new('RGB', (640, 360), (120, 190, 240)).save(frame)
            plain = publish.draw_thumbnail(frame, '', '', Path(folder) / 'plain.jpg')
            drawn = publish.draw_thumbnail(frame, '2단 점프', '3편', Path(folder) / 'drawn.jpg')
            with Image.open(drawn) as image, Image.open(plain) as empty:
                self.assertEqual((image.size, image.format), ((1280, 720), 'JPEG'))
                # The yellow of the first line and of the label is drawn where the plain picture has none.
                def yellow(picture):
                    small = picture.resize((320, 180))
                    pixels = (small.getpixel((x, y)) for x in range(320) for y in range(180))
                    return sum(1 for r, g, b in pixels if r > 230 and g > 190 and b < 120)
                self.assertEqual(yellow(empty.convert('RGB')), 0)
                self.assertGreater(yellow(image.convert('RGB')), 400)


class MusicSetTest(unittest.TestCase):
    def test_the_bundled_set_has_a_track_for_every_mood(self):
        library = bgm_library.load()
        ids = {track['id'] for track in library['tracks']}
        self.assertTrue(set(bgm_library.MOODS.values()) <= ids)
        self.assertIn(bgm_library.DEFAULT, ids)
        self.assertTrue(all(track['name'] and track['use'] and track['duration'] > 20 for track in library['tracks']))

    def test_the_recipes_biggest_fun_picks_the_track(self):
        library = bgm_library.load()
        pick = lambda fun, choice='auto': (bgm_library.pick(library, {'fun': fun}, choice) or {}).get('id')
        self.assertEqual(pick({'laugh': 25, 'tension': 15, 'achieve': 40, 'empathy': 5, 'learn': 15}), 'proud')
        self.assertEqual(pick({'laugh': 10, 'tension': 60, 'achieve': 10, 'empathy': 10, 'learn': 10}), 'tense')
        self.assertEqual(pick({}), bgm_library.DEFAULT)
        self.assertEqual(pick({'tension': 100}, 'chill'), 'chill')
        self.assertEqual(pick({'tension': 100}, 'gone'), 'tense')  # a track that no longer exists counts as 'auto'
        self.assertIsNone(pick({'tension': 100}, 'off'))

    def test_a_broken_set_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(bgm_library.BgmLibraryError):
                bgm_library.load(folder)
            (Path(folder) / 'library.json').write_text(json.dumps({'version': '1', 'tracks': [
                {'id': 'a', 'file': 'a.m4a', 'name': '가', 'use': '나', 'duration': 10}]}), encoding='utf-8')
            with self.assertRaises(bgm_library.BgmLibraryError):
                bgm_library.load(folder)  # the file is missing


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class FinishRenderTest(unittest.TestCase):
    """Two scenes of one voiced line each (0.6 s from 0.4 s: 1.4 s a scene); the second scene's cut has footage."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.set_settings({'ai': ai_block('gemini')})
        self.fake = RouterFake(answer=WORDS)
        previous = ai_router.FAKE
        ai_router.FAKE = self.fake
        self.addCleanup(setattr, ai_router, 'FAKE', previous)
        # A music set and a sound set of the tests' own: a low hum, and the two sounds of the opening.
        music = self.root / 'bgm'
        music.mkdir()
        self.make('bgm/hum.wav', ['-f', 'lavfi', '-i', 'sine=frequency=150:sample_rate=48000:duration=3', '-c:a', 'pcm_s16le'])
        (music / 'library.json').write_text(json.dumps({'version': 'test-1', 'tracks': [
            {'id': 'proud', 'file': 'hum.wav', 'name': '뿌듯한', 'use': '해냈을 때', 'duration': 3}]}, ensure_ascii=False), encoding='utf-8')
        sounds = self.root / 'sfx'
        sounds.mkdir()
        self.make('sfx/tick.wav', ['-f', 'lavfi', '-i', 'sine=frequency=2000:sample_rate=48000:duration=0.2', '-c:a', 'pcm_s16le'])
        (sounds / 'library.json').write_text(json.dumps({'version': 'test-1', 'sounds': [
            {'id': 'whoosh1', 'file': 'tick.wav', 'name': '휙', 'use': '', 'duration': .2},
            {'id': 'thud', 'file': 'tick.wav', 'name': '쿵', 'use': '', 'duration': .2}]}, ensure_ascii=False), encoding='utf-8')
        self.studio.assembly.bgm_folder, self.studio.assembly.sfx_folder = music, sounds
        self.clip = self.make('demo.mp4', ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30:duration=3', '-pix_fmt', 'yuv420p'])
        self.pid = self.studio.new_project('2단 점프 넣기', 'script')['id']
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '문제', 'script': '[하이작]\n첫 줄이에요',
                   'cuts': [{'id': 'c1', 'source': 'manual', 'content': '', 'camera': None, 'effects': []}]},
                  {**copy.deepcopy(DEFAULT_SCENE), 'id': 's2', 'title': '결과', 'script': '[Claude]\n둘째 줄이에요',
                   'cuts': [{'id': 'c2', 'source': 'manual', 'content': '', 'camera': None, 'effects': []}]}]

        def setup(p):
            p['scenes'] = scenes
            p['episode'] = {**p['episode'], 'confirmedAt': now(), 'topic': {'title': '2단 점프 넣기', 'logline': ''}}
            p['footage'] = {'cuts': {'c2': {'source': 'file', 'path': str(self.clip), 'media': 'video', 'duration': 3}}}
        self.studio.store.mutate(self.pid, setup)
        for line in voice_lines(self.studio.store.get(self.pid)):
            data = self.make(f'voice-{line["key"]}.wav', ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=0.6',
                                                         '-af', 'volume=0.1']).read_bytes()
            self.studio.voice.record(self.pid, line['key'], io.BytesIO(data), len(data))

    def make(self, name, args):
        path = self.root / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', *args, str(path)], check=True, capture_output=True)
        return path

    def render(self):
        job = self.studio.assembly.start(self.pid, {})
        for _ in range(4000):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.05)
        self.fail('the render did not end')

    def rendered(self):
        state = self.render()
        self.assertEqual(state['status'], 'succeeded', state)
        return state['result']

    def capture_render(self, fail=()):
        """Wraps media.render: records what it got; the calls numbered in `fail` (from 1) raise."""
        real, seen = self.studio.media.render, []

        def render(project, *args, **kwargs):
            seen.append(copy.deepcopy(project))
            if len(seen) in fail:
                raise RuntimeError('ffmpeg refused')
            return real(project, *args, **kwargs)
        self.studio.media.render = render
        return seen

    def test_one_press_makes_the_video_the_short_and_the_thumbnail(self):
        seen = self.capture_render()
        result = self.rendered()
        export, media, store = result['export'], self.studio.media, self.studio.store
        wide = media.probe(store.resolve_export(self.pid, export['id']))
        self.assertEqual((wide['width'], wide['height']), (1920, 1080))
        # The opening (as long as the scene it shows when that is under two seconds), then both scenes.
        self.assertAlmostEqual(wide['duration'], min(HOOK_SECONDS, 1.4) + 1.4 + 1.4, delta=.2)
        tall = media.probe(store.resolve_export(self.pid, export['id'], 'shorts'))
        self.assertEqual((tall['width'], tall['height'], len(tall['audioStreams'])), (1080, 1920, 1))
        self.assertAlmostEqual(tall['duration'], wide['duration'], delta=.1)
        self.assertEqual((export['shorts']['name'], export['thumbnail']['name']), ('shorts.mp4', 'thumbnail.jpg'))
        with Image.open(store.resolve_export(self.pid, export['id'], 'thumbnail')) as image:
            self.assertEqual(image.size, (1280, 720))
        self.assertEqual(export['finish']['bgm'], {'id': 'proud', 'name': '뿌듯한'})
        self.assertEqual(export['finish']['hook'], WORDS['hook'])
        self.assertNotIn('errors', export['finish'])
        # The quiet voice is brought up to YouTube's loudness.
        self.assertEqual(export['finish']['loudness']['target'], LOUDNESS)
        self.assertGreater(export['finish']['loudness']['gain'], 3)
        # What the renderer was asked for: the opening first, in both shapes; the hook words over the wide one only.
        self.assertEqual(len(seen), 2)
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']], ['hook', 's1', 's2'])
        hook = seen[0]['scenes'][0]
        self.assertEqual((hook['videoAssetId'], hook['fx']['texts'][0]['kind']), ('v2', 'hook'))
        self.assertEqual(hook['fx']['texts'][0]['text'], publish.two_lines(WORDS['hook']))
        self.assertEqual(seen[0]['bgmAssetId'], 'bgm')
        self.assertEqual(seen[0]['style']['captionBold'], True)
        self.assertEqual(seen[0]['scenes'][2]['captions'][0]['speaker'], 'Claude')
        self.assertEqual(seen[0]['scenes'][2]['captions'][0]['text'], '둘째 줄이에요')
        self.assertNotIn('speaker', seen[0]['scenes'][1]['captions'][0])  # my own line carries no name
        self.assertEqual((seen[1]['style']['outputWidth'], seen[1]['style']['outputHeight']), (1080, 1920))
        self.assertEqual(seen[1]['scenes'][0]['fx']['texts'], [])
        self.assertEqual(seen[1]['layout']['headline']['text'], publish.two_lines(WORDS['hook']))
        self.assertIn('1편', seen[1]['layout']['tag']['text'])
        captions = (Path(result['metadataPath']).parent / 'captions.ass').read_text(encoding='utf-8-sig')
        self.assertIn('fxHook', captions)
        self.assertIn('Claude', captions)
        # The project keeps the AI's words, and only one folder of the render is left.
        record = store.get(self.pid)['publish']
        self.assertEqual((record['ai']['hook'], record['ai']['by'], record['asked']), (WORDS['hook'], 'gemini', record['ai']['fingerprint']))
        exports = store.project_dir(self.pid) / 'exports'
        self.assertEqual(len(list(exports.iterdir())), 1)

    def test_the_ai_is_asked_once_for_a_script(self):
        self.studio.set_settings({'videoShorts': False})
        self.rendered()
        self.rendered()
        self.assertEqual(self.fake.calls, [('gemini', 'draft')])
        self.assertTrue(self.fake.prompts[0].startswith(publish.MARKER))
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script='[하이작]\n바뀐 줄이에요'))
        export = self.rendered()['export']
        self.assertEqual(len(self.fake.calls), 2)
        self.assertEqual(export['finish']['hook'], WORDS['hook'])

    def test_effects_are_listed_after_the_opening_and_the_fade_in_gives_way_to_it(self):
        self.studio.set_settings({'videoShorts': False, 'fxScreen': True})
        cues = {'cues': [{'kind': 'fade_in'}, {'kind': 'title', 'scene': 1, 'text': '2단 점프'}, {'kind': 'fade_out'}]}
        self.fake.answer = lambda prompt: WORDS if prompt.startswith(publish.MARKER) else cues
        seen = self.capture_render()
        export = self.rendered()['export']
        self.assertNotIn('error', export['fx'])
        opening = seen[0]['scenes'][0]['duration']
        self.assertEqual(seen[0]['scenes'][0]['id'], 'hook')
        # An opening that shows the result does not come up out of black, and the list does not say it did.
        self.assertEqual((seen[0]['fx']['fadeIn'], seen[0]['fx']['fadeInAudio']), (0, 0))
        self.assertGreater(seen[0]['fx']['fadeOut'], 0)
        kinds = [item['kind'] for item in export['fx']['items']]
        self.assertEqual(kinds, ['title', 'fade_out'])
        self.assertGreaterEqual(export['fx']['items'][0]['at'], opening)

    def test_without_an_answer_the_topic_opens_the_video(self):
        self.studio.set_settings({'videoShorts': False})
        self.fake.error = AIError('느려요', code='timeout')
        export = self.rendered()['export']
        self.assertEqual(export['finish']['hook'], '2단 점프 넣기')
        record = self.studio.store.get(self.pid)['publish']
        self.assertNotIn('ai', record)
        self.assertEqual(record['asked'], publish.fingerprint(self.studio.store.get(self.pid)))
        self.rendered()
        self.assertEqual(len(self.fake.calls), 1)  # not asked again for the same script

    def test_my_own_words_and_music_choice_are_used(self):
        self.studio.set_settings({'videoShorts': False})
        self.studio.publish.apply(self.pid, {'hook': '내가 쓴 글자', 'bgm': 'off'})
        export = self.rendered()['export']
        self.assertEqual((export['finish']['hook'], export['finish']['bgm']), ('내가 쓴 글자', None))
        state = self.studio.publish.state(self.pid)
        self.assertEqual((state['words']['hook'], state['words']['source'], state['words']['thumbnail']), ('내가 쓴 글자', 'mine', WORDS['thumbnail']))
        self.assertEqual((state['bgm']['choice'], state['bgm']['auto'], state['number']), ('off', 'proud', 1))
        self.studio.publish.apply(self.pid, {'hook': ''})  # back to the AI's
        self.assertEqual(self.studio.publish.state(self.pid)['words']['source'], 'ai')
        for wrong in ({}, {'hook': '가' * 19}, {'thumbnail': 5}, {'bgm': 'gone'}, 'x'):
            with self.assertRaises(Invalid, msg=wrong):
                self.studio.publish.apply(self.pid, wrong)

    def test_each_switch_leaves_its_part_out(self):
        self.studio.set_settings({'videoHook': False, 'videoBgm': False, 'videoShorts': False})
        seen = self.capture_render()
        export = self.rendered()['export']
        self.assertEqual(len(seen), 1)
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']], ['s1', 's2'])
        self.assertNotIn('bgmAssetId', seen[0])
        self.assertNotIn('shorts', export)
        self.assertIn('thumbnail', export)
        self.assertEqual((export['finish']['hook'], export['finish']['bgm']), (None, None))
        self.assertAlmostEqual(export['duration'], 2.8, delta=.15)

    def test_switched_off_the_video_is_as_it_was_and_nobody_is_asked(self):
        self.studio.set_settings({'videoFinish': False})
        seen = self.capture_render()
        export = self.rendered()['export']
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]['scenes'][1]['captions'][0]['text'], 'Claude: 둘째 줄이에요')
        self.assertTrue(all(key not in seen[0] for key in ('loudness', 'bgmAssetId', 'layout')))
        self.assertTrue(all(key not in export for key in ('shorts', 'thumbnail', 'finish')))
        self.assertNotIn('publish', self.studio.store.get(self.pid))

    def test_an_episode_of_one_scene_has_no_opening(self):
        self.studio.set_settings({'videoShorts': False})
        self.studio.store.mutate(self.pid, lambda p: p.update(scenes=p['scenes'][1:]))
        seen = self.capture_render()
        export = self.rendered()['export']
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']], ['s2'])
        self.assertIsNone(export['finish']['hook'])

    def test_a_failed_short_still_leaves_the_video(self):
        self.capture_render(fail=(2,))
        export = self.rendered()['export']
        self.assertNotIn('shorts', export)
        self.assertIn('thumbnail', export)
        self.assertEqual([e['code'] for e in export['finish']['errors']], ['shorts_failed'])
        self.assertTrue(self.studio.store.resolve_export(self.pid, export['id']).is_file())
        with self.assertRaises(Invalid):
            self.studio.store.resolve_export(self.pid, export['id'], 'shorts')

    def test_a_finish_that_cannot_be_made_is_left_out(self):
        seen = self.capture_render(fail=(1,))
        export = self.rendered()['export']
        self.assertEqual(len(seen), 2)  # with the finish, then the plain video; no vertical one after that
        self.assertTrue(all(key not in seen[1] for key in ('loudness', 'bgmAssetId')))
        self.assertEqual([e['code'] for e in export['finish']['errors']], ['finish_failed'])
        self.assertEqual((export['finish']['hook'], export['finish']['bgm']), (None, None))
        self.assertTrue(all(key not in export for key in ('shorts', 'thumbnail')))

    def test_new_words_can_be_asked_for_and_nothing_is_asked_on_the_paid_api(self):
        job = self.studio.publish.start(self.pid)
        for _ in range(400):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                break
            time.sleep(.05)
        self.assertEqual(state['status'], 'succeeded', state)
        self.assertEqual(self.studio.publish.state(self.pid)['words']['titles'], WORDS['titles'])
        self.assertTrue(self.studio.publish.state(self.pid)['changedAt'])
        self.studio.set_settings({'ai': ai_block('codex')})
        self.studio.ai.provider = 'api'
        with self.assertRaises(Invalid):
            self.studio.publish.start(self.pid)

    def test_the_settings_take_only_true_or_false(self):
        for key in ('videoFinish', 'videoBgm', 'videoHook', 'videoShorts'):
            with self.assertRaises(Invalid, msg=key):
                self.studio.set_settings({key: 'yes'})
        self.assertIs(self.studio.set_settings({'videoBgm': False})['videoBgm'], False)


if __name__ == '__main__':
    unittest.main()
