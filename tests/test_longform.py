"""The long-video finish (studio/longform.py and its place in studio/assemble.py): chapter cards, the series' 3D
models shown once, the closing card, the badge on build cuts and the chapter list for YouTube."""
import copy
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from studio import ai_router, longform
from studio.assemble import shown_span
from studio.fonts import prepare_render_font
from studio.media import NVENC, X264, MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, now
from studio.voice import voice_lines

try:
    from ai_fixture import FakeAI as RouterFake
except ImportError:  # run as tests.test_longform
    from tests.ai_fixture import FakeAI as RouterFake

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
WORDS = {'hook': '검이 번쩍?', 'thumbnail': '3연속 베기', 'titles': ['검을 쥐었어요'], 'description': '검을 휘둘러요.', 'tags': ['게임개발']}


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


class RulesTest(unittest.TestCase):
    def test_the_closing_card_counts_only_what_there_is(self):
        self.assertEqual(longform.stats(7, 214, 38, 9), [('7개', '장면을 만들었어요'), ('214분', 'AI가 게임을 만든 시간'),
                                                        ('38개', '테스트를 통과했어요'), ('9개', '3D 모델이 들어갔어요')])
        self.assertEqual(longform.stats(3, 0, None, 0), [('3개', '장면을 만들었어요')])

    def test_youtube_chapters_begin_at_zero_and_are_never_too_short(self):
        titles = ['모델', '베기', '드론', '보스']
        # A long opening is a chapter of its own.
        marks = longform.youtube_chapters([12.5, 40, 70.9, 101], titles)
        self.assertEqual(marks, [{'at': 0, 'title': '미리 보기'}, {'at': 12, 'title': '모델'}, {'at': 40, 'title': '베기'},
                                 {'at': 70, 'title': '드론'}, {'at': 101, 'title': '보스'}])
        self.assertEqual(longform.chapter_text(marks), '0:00 미리 보기\n0:12 모델\n0:40 베기\n1:10 드론\n1:41 보스')
        # A short one joins the first scene.
        self.assertEqual(longform.youtube_chapters([2, 30, 60, 90], titles)[0], {'at': 0, 'title': '모델'})
        # YouTube shows nothing when a chapter is under ten seconds or there are fewer than three.
        self.assertIsNone(longform.youtube_chapters([2, 30, 36, 90], titles))
        self.assertIsNone(longform.youtube_chapters([2, 30], titles[:2]))
        self.assertIsNone(longform.youtube_chapters([], []))
        self.assertEqual(longform.youtube_chapters([0, 20, 40], ['', ' 둘  셋 ', None])[0]['title'], '장면 1')
        self.assertEqual(longform.chapter_text(None), '')

    def test_the_music_changes_with_the_story(self):
        known = {'bright', 'chill', 'tense', 'proud'}
        # The picked mood opens, the middle scene turns tense, and the last scene is proud.
        self.assertEqual(longform.music_arc([10, 40, 70, 100, 130, 160, 190], 230, 'bright', known),
                         [('bright', 0.0, 100), ('tense', 100, 190), ('proud', 190, 230)])
        self.assertEqual(longform.music_arc([5, 30, 60], 90, 'proud', known), [('proud', 0.0, 30), ('tense', 30, 60), ('proud', 60, 90)])
        # The same mood twice in a row is one stretch, and a stretch too short to hear joins the one before it.
        self.assertEqual(longform.music_arc([5, 30, 60], 90, 'tense', known), [('tense', 0.0, 60), ('proud', 60, 90)])
        self.assertEqual(longform.music_arc([5, 30, 88], 90, 'bright', known), [('bright', 0.0, 30), ('tense', 30, 90)])
        # One track throughout is no arc; nor is a video of two scenes.
        self.assertIsNone(longform.music_arc([5, 30, 60], 90, 'bright', {'bright'}))
        self.assertIsNone(longform.music_arc([5, 30], 60, 'bright', known))
        graph = longform.music_filter([('bright', 0.0, 30), ('tense', 30, 60)])
        self.assertIn('afade=t=out:st=30.000:d=1.8', graph)
        self.assertIn('afade=t=in:d=1.8,adelay=30000:all=1', graph)
        self.assertTrue(graph.endswith('[m0][m1]amix=inputs=2:duration=longest:normalize=0[a]'))

    def test_the_preview_flashes_a_few_scenes_spread_over_the_episode(self):
        self.assertEqual(longform.tease_picks([1, 2, 3]), [1, 2, 3])
        self.assertEqual(longform.tease_picks([1, 2, 3, 4, 5, 6]), [1, 3, 4, 6])
        self.assertEqual(longform.tease_picks(range(1, 10), 3), [1, 5, 9])
        self.assertEqual(longform.tease_picks([]), [])
        self.assertTrue(all(0 <= at < longform.TEASE for _, at in longform.tease_sounds()))
        # A flash is as long as the renderer counts it: an effect that ends a hair past it costs the whole finish.
        self.assertLessEqual(shown_span(2.2, .8), (2.2 + .8) - 2.2)
        self.assertLess(shown_span(2.2, .8), .8)
        self.assertEqual(shown_span(10.635, 2.0), 2.0)

    def test_every_sound_falls_inside_its_card(self):
        self.assertTrue(all(0 <= at < longform.CHAPTER for _, at in longform.chapter_sounds()))
        for count in (1, 5, 10):
            self.assertTrue(all(0 <= at < longform.materials_length(count) for _, at in longform.materials_sounds(count)), count)
        self.assertTrue(all(0 <= at < longform.CLOSING for _, at in longform.closing_sounds(4)))


class CardsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.picture = self.root / 'concept.png'
        Image.new('RGB', (640, 480), '#3355aa').save(self.picture)

    def test_cards_are_drawn_the_size_of_the_frame(self):
        back = longform.backdrop(self.picture)
        self.assertGreater(back.width, longform.W)
        seconds, draw = longform.chapter(2, 7, '검을 쥐고 3연속 베기', back)
        self.assertEqual(seconds, longform.CHAPTER)
        self.assertEqual({draw(u).size for u in (0, .3, seconds)}, {(longform.W, longform.H)})
        # A title too long for two lines is made smaller, never cut off the frame.
        long_title = '아주 아주 길어서 두 줄에도 다 들어가지 않을 것 같은 장면의 제목이에요 정말로요'
        self.assertEqual(longform.chapter(1, 3, long_title, longform.backdrop())[1](1).size, (longform.W, longform.H))
        models = [{'label': f'모델 {n}', 'prompt': '은백색 장갑의 사무라이 로봇 ' * 6, 'image': self.picture} for n in range(12)]
        seconds, draw = longform.materials(models)
        self.assertAlmostEqual(seconds, longform.materials_length(longform.MODELS_MOST))  # no more tiles than fit
        self.assertEqual({draw(u).size for u in (.5, longform.TYPE + .5, seconds - .1)}, {(longform.W, longform.H)})
        self.assertEqual(longform.materials(models[:1])[1](6).size, (longform.W, longform.H))
        seconds, draw = longform.closing(longform.stats(7, 214, 38, 9), back, self.picture)
        self.assertEqual({draw(u).size for u in (.2, 2, seconds)}, {(longform.W, longform.H)})
        self.assertEqual(longform.closing(longform.stats(3, 5, 0, 0), back, self.root / 'gone.png')[1](3).size, (longform.W, longform.H))

    def test_a_card_becomes_a_video_at_least_as_long_as_asked(self):
        seconds, draw = longform.chapter(1, 3, '첫 장면', longform.backdrop())
        target = longform.write(self.root / 'card.mp4', .5, draw, str(FFMPEG), self.root)
        info = MediaEngine(ffmpeg=FFMPEG).probe(target)
        self.assertEqual((info['width'], info['height']), (longform.W, longform.H))
        self.assertGreaterEqual(info['duration'], .5)
        # A frame of it can be taken for a backdrop; one of a file that is not there cannot.
        self.assertTrue(longform.grab(target, .2, self.root / 'frame.png', str(FFMPEG), self.root).is_file())
        self.assertIsNone(longform.grab(self.root / 'gone.mp4', 0, self.root / 'none.png', str(FFMPEG), self.root))
        stop = threading.Event()
        stop.set()
        with self.assertRaises(RuntimeError):
            longform.write(self.root / 'stopped.mp4', .5, draw, str(FFMPEG), self.root, stop)

    def test_a_card_nvenc_fails_at_is_drawn_again_for_libx264(self):
        seconds, draw = longform.chapter(1, 3, '첫 장면', longform.backdrop())
        real, asked = longform.h264_args, []

        def h264_args(encoder, crf, speed='veryfast'):
            asked.append((encoder, crf))
            return ['-c:v', 'no_such_encoder'] if encoder == NVENC else real(encoder, crf, speed)
        with mock.patch.object(longform, 'h264_args', h264_args):
            target = longform.write(self.root / 'card.mp4', .5, draw, str(FFMPEG), self.root, encoder=NVENC)
        self.assertEqual(asked, [(NVENC, 16), (X264, 16)])
        info = MediaEngine(ffmpeg=FFMPEG).probe(target)
        self.assertEqual((info['videoCodec'], info['width'], info['height']), ('h264', longform.W, longform.H))
        self.assertGreaterEqual(info['duration'], .5)

    def test_the_tracks_of_an_arc_become_one_bed(self):
        tones = {}
        for name, pitch in (('bright', 330), ('tense', 660)):
            tones[name] = self.root / f'{name}.wav'
            subprocess.run([str(FFMPEG), '-v', 'error', '-y', '-f', 'lavfi', '-i', f'sine=frequency={pitch}:sample_rate=48000:duration=1.5',
                            '-c:a', 'pcm_s16le', str(tones[name])], check=True, capture_output=True)
        bed = longform.music([('bright', 0.0, 5), ('tense', 5, 11)], tones, self.root / 'music.wav', str(FFMPEG), self.root)
        info = MediaEngine(ffmpeg=FFMPEG).probe(bed)
        self.assertAlmostEqual(info['duration'], 13, delta=.2)  # the whole video and a little more, the short tracks looped
        self.assertEqual(len(info['audioStreams']), 1)
        with self.assertRaises(RuntimeError):
            longform.music([('bright', 0.0, 5), ('tense', 5, 11)], {'bright': tones['bright'], 'tense': self.root / 'gone.wav'},
                           self.root / 'none.wav', str(FFMPEG), self.root)

    def test_the_liveliest_moment_of_a_stretch_is_found(self):
        # Two still seconds, one that moves, two still ones.
        still = 'color=c=0x334455:s=320x180:r=30'
        film = self.root / 'film.mp4'
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', '-f', 'lavfi', '-t', '2', '-i', still, '-f', 'lavfi', '-t', '1', '-i',
                        'testsrc2=size=320x180:rate=30', '-f', 'lavfi', '-t', '2', '-i', still, '-filter_complex',
                        '[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]', '-map', '[v]', '-pix_fmt', 'yuv420p', str(film)],
                       check=True, capture_output=True)
        found = longform.liveliest(film, 0, 5, .8, str(FFMPEG), self.root)
        self.assertTrue(1.6 <= found <= 2.4, found)
        # Asked about the still end only, it stays inside that stretch.
        self.assertTrue(3.2 <= longform.liveliest(film, 3.2, 1.6, .8, str(FFMPEG), self.root) <= 4.0)
        # What cannot be measured begins a little under the middle; a stretch as short as the flash at its start.
        self.assertAlmostEqual(longform.liveliest(self.root / 'gone.mp4', 10, 4.8, .8, str(FFMPEG), self.root), 10 + 4 * longform.TEASE_INTO)
        self.assertAlmostEqual(longform.liveliest(film, 1, .8, .8, str(FFMPEG), self.root), 1)

    def test_the_badge_says_how_long_the_ai_took(self):
        with Image.open(longform.build_badge(self.root / 'badge.png', 34)) as badge:
            self.assertEqual((badge.size, badge.mode), ((longform.W, longform.H), 'RGBA'))
            self.assertEqual(badge.getpixel((longform.W - 5, longform.H - 5))[3], 0)   # clear but for its corner
            self.assertGreater(badge.getpixel((120, 80))[3], 200)
        self.assertTrue(longform.build_badge(self.root / 'plain.png').is_file())
        graph = longform.build_filter(12.5, 'scale=1920:1080', 4)
        self.assertIn('setpts=PTS/12.5000,scale=1920:1080', graph)
        self.assertIn('t/4.0000', graph)
        self.assertNotIn('crop=', graph)
        self.assertIn('setpts=PTS/2.0000,crop=iw*0.6200:ih*0.6200:iw*0.1000:ih*0.2500,scale=',
                      longform.build_filter(2, 'scale=1920:1080', 4, (.1, .25, .62, .62)))

    def test_the_empty_pictures_of_a_fast_forward_film_are_left_out(self):
        def film(name, *parts):
            # Each part: (a lavfi picture source, seconds), ten pictures a second.
            inputs = [arg for source, seconds in parts
                      for arg in ('-f', 'lavfi', '-i', f'{source}{":" if "=" in source else "="}s=320x180:r=10:d={seconds}')]
            graph = ''.join(f'[{index}:v]' for index in range(len(parts))) + f'concat=n={len(parts)}:v=1[v]'
            target = self.root / name
            subprocess.run([str(FFMPEG), '-v', 'error', *inputs, '-filter_complex', graph, '-map', '[v]', '-pix_fmt', 'yuv420p',
                            str(target)], check=True)
            return target

        grey = 'color=c=0x555555'
        mixed = film('mixed.mp4', ('testsrc2', 2), (grey, 1), ('testsrc2', 2))
        level, rate, left = longform.lively_part(mixed, 5, ffmpeg=FFMPEG)
        self.assertAlmostEqual(rate, 10, delta=.5)
        self.assertAlmostEqual(left, 4, delta=.3)          # the grey second is what goes
        # Nothing is left out of a film that has its colour all through, of one that is mostly empty, or of none.
        self.assertIsNone(longform.lively_part(film('full.mp4', ('testsrc2', 3)), 3, ffmpeg=FFMPEG))
        self.assertIsNone(longform.lively_part(film('empty.mp4', ('testsrc2', 1), (grey, 4)), 5, ffmpeg=FFMPEG))
        self.assertIsNone(longform.lively_part(self.root / 'gone.mp4', 5, ffmpeg=FFMPEG))

        # The cut made with it: four seconds of the film's own pictures, none of the grey ones.
        badge = longform.build_badge(self.root / 'badge.png')
        cut = self.root / 'cut.mp4'
        subprocess.run([str(FFMPEG), '-v', 'error', '-i', str(mixed), '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-loop', '1',
                        '-framerate', '10', '-i', str(badge), '-f', 'lavfi', '-i', longform.bar_source(), '-filter_complex',
                        longform.build_filter(1, 'scale=320:180,fps=10', 4, None, (level, rate, 0)), '-map', '[v]', '-an',
                        '-t', '4', '-pix_fmt', 'yuv420p', str(cut)], check=True)
        shown = subprocess.run([str(FFMPEG), '-v', 'error', '-i', str(cut), '-vf',
                                'crop=160:90:160:90,signalstats,metadata=print:key=lavfi.signalstats.SATAVG:file=-', '-f', 'null', '-'],
                               capture_output=True, check=True).stdout.decode()
        colours = [float(line.split('=', 1)[1]) for line in shown.splitlines() if line.startswith('lavfi.signalstats.SATAVG=')]
        self.assertGreaterEqual(len(colours), 38)
        self.assertGreater(min(colours), level / 2)        # a grey picture has no colour at all

    def test_a_build_film_shorter_than_its_slot_plays_slower_instead_of_standing_still(self):
        # Minutes of film into a few seconds: as fast as allowed, and its end is what is kept.
        self.assertEqual(longform.build_pace(600, 5, 16), (16, 520))
        self.assertEqual(longform.build_pace(40, 5, 16), (8, 0))
        # The editor's own fast-forward film is shorter than a long slot: it fills the slot, slower.
        speed, start = longform.build_pace(8.5, 15, 16)
        self.assertAlmostEqual(speed * 15, 8.5)
        self.assertEqual(start, 0)
        # Only so slow: a film far too short ends before its slot does.
        self.assertEqual(longform.build_pace(2, 20, 16), (longform.SLOWEST, 0))


class LongVideoTest(unittest.TestCase):
    """Three scenes, the last one built by the AI in a game whose series has a 3D model."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.set_settings({'ai': ai_block('gemini'), 'videoBgm': False, 'videoShorts': False, 'fxSound': False, 'fxScreen': False})
        previous = ai_router.FAKE
        ai_router.FAKE = RouterFake(answer=WORDS)
        self.addCleanup(setattr, ai_router, 'FAKE', previous)
        sounds = self.root / 'sfx'
        sounds.mkdir()
        self.make('sfx/tick.wav', ['-f', 'lavfi', '-i', 'sine=frequency=2000:sample_rate=48000:duration=0.2', '-c:a', 'pcm_s16le'])
        (sounds / 'library.json').write_text(json.dumps({'version': 'test-1', 'sounds': [
            {'id': name, 'file': 'tick.wav', 'name': name, 'use': '', 'duration': .2}
            for name in ('whoosh1', 'thud', 'pop1', 'click', 'sparkle')]}, ensure_ascii=False), encoding='utf-8')
        self.studio.assembly.sfx_folder = sounds
        self.clip = self.make('demo.mp4', ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30:duration=3', '-pix_fmt', 'yuv420p'])
        self.built = self.make('built.mp4', ['-f', 'lavfi', '-i', 'testsrc=size=640x360:rate=30:duration=6', '-pix_fmt', 'yuv420p'])
        self.sid = self.studio.series.create({'name': '네온 로닌'})['id']
        self.pid = self.studio.new_project('검을 쥐었어요', 'script')['id']
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': f's{n}', 'title': title, 'script': f'[하이작]\n{n}번째 줄이에요',
                   'cuts': [{'id': f'c{n}', 'source': 'manual', 'content': '', 'camera': None, 'effects': []}]}
                  for n, title in enumerate(('모델', '검', '결과'), 1)]

        def setup(p):
            p['seriesId'] = self.sid
            p['scenes'] = scenes
            p['episode'] = {**p['episode'], 'confirmedAt': now(), 'topic': {'title': '검을 쥐었어요', 'logline': ''}}
            p['footage'] = {'cuts': {f'c{n}': {'source': 'file', 'path': str(self.clip), 'media': 'video', 'duration': 3} for n in (1, 2, 3)}}
            p['production'] = {'scenes': {'s3': {'status': 'done', 'startedAt': '2026-12-01T10:00:00+00:00',
                                                'finishedAt': '2026-12-01T10:34:10+00:00', 'tests': {'passed': 12, 'failed': 0}}}}
        self.studio.store.mutate(self.pid, setup)
        for line in voice_lines(self.studio.store.get(self.pid)):
            data = self.make(f'voice-{line["key"]}.wav', ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=0.6',
                                                         '-af', 'volume=0.1']).read_bytes()
            self.studio.voice.record(self.pid, line['key'], io.BytesIO(data), len(data))

    def make(self, name, args):
        path = self.root / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', *args, str(path)], check=True, capture_output=True)
        return path

    def model(self):
        files = self.root / 'files'
        files.mkdir(exist_ok=True)
        Image.new('RGB', (256, 256), '#88aacc').save(files / 'hero.png')
        (files / 'torii.glb').write_bytes(b'glTF' + bytes(40))
        return self.studio.models3d.import_files(self.sid, {'name': 'Torii', 'label': '도리이', 'kind': 'prop', 'height': 6,
                                                            'prompt': '보라색 네온이 흐르는 신사 문', 'model': str(files / 'torii.glb'),
                                                            'concept': str(files / 'hero.png')})

    def rendered(self):
        real, seen = self.studio.media.render, []

        def render(project, *args, **kwargs):
            seen.append(copy.deepcopy(project))
            return real(project, *args, **kwargs)
        self.studio.media.render = render
        job = self.studio.assembly.start(self.pid, {})
        for _ in range(6000):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                break
            time.sleep(.05)
        self.studio.media.render = real
        self.assertEqual(state['status'], 'succeeded', state)
        return state['result']['export'], seen

    def test_cards_go_between_the_scenes(self):
        self.model()
        export, seen = self.rendered()
        scenes = seen[0]['scenes']
        self.assertEqual([scene['id'] for scene in scenes],
                         ['hook', 'tease-1', 'tease-2', 'materials', 'chapter-1', 's1', 'chapter-2', 's2', 'chapter-3', 's3', 'closing'])
        self.assertEqual([scene.get('extra') for scene in scenes if scene.get('extra')],
                         ['tease', 'tease', 'materials', 'chapter', 'chapter', 'chapter', 'closing'])
        self.assertEqual(export['finish']['long'], {'chapters': 3, 'models': 1, 'closing': True, 'tease': 2})
        # The preview flashes the other scenes' own footage (the opening already showed the last one), each inside it.
        flashes = scenes[1:3]
        self.assertEqual([flash['videoAssetId'] for flash in flashes], ['v1', 'v2'])
        self.assertNotIn(scenes[0]['videoAssetId'], ('v1', 'v2'))
        for flash, shown in zip(flashes, (scenes[5], scenes[7])):
            self.assertGreaterEqual(flash['duration'], longform.TEASE)
            self.assertGreaterEqual(flash['videoIn'], 0)
            self.assertLessEqual(flash['videoOut'], shown['duration'] + 1e-6)
            self.assertAlmostEqual(flash['videoOut'] - flash['videoIn'], flash['duration'])
        self.assertNotIn('errors', export['finish'])
        # The video is as long as its scenes and cards together.
        self.assertAlmostEqual(export['duration'], sum(scene['duration'] for scene in scenes), delta=.3)
        self.assertGreater(export['duration'], 3 * 1.4 + 3 * longform.CHAPTER + longform.materials_length(1) + longform.CLOSING)
        # Scenes this short are no chapters to YouTube, so no list is kept.
        self.assertNotIn('chapters', export)
        self.assertIn('thumbnail', export)

    def test_long_scenes_leave_a_chapter_list(self):
        # Each scene's line is a long one, so every chapter passes YouTube's ten seconds.
        def longer(p):
            for scene in p['scenes']:
                scene['script'] = '[Claude]\n' + '아주 긴 줄이에요 ' * 16
        self.studio.store.mutate(self.pid, longer)
        export, seen = self.rendered()
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']][:5],
                         ['hook', 'tease-1', 'tease-2', 'chapter-1', 's1'])  # no model: no materials
        self.assertEqual(export['finish']['long'], {'chapters': 3, 'models': 0, 'closing': True, 'tease': 2})  # scenes, minutes and tests
        self.assertEqual([mark['title'] for mark in export['chapters']], ['모델', '검', '결과'])
        self.assertEqual(export['chapters'][0]['at'], 0)
        starts, clock = {}, 0.0
        for scene in seen[0]['scenes']:
            starts[scene['id']] = clock
            clock += scene['duration']
        self.assertEqual(export['chapters'][1]['at'], int(starts['chapter-2']))

    def test_the_music_follows_the_scenes_unless_a_track_was_picked(self):
        music = self.root / 'bgm'
        music.mkdir()
        self.make('bgm/bed.wav', ['-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=48000:duration=2', '-c:a', 'pcm_s16le'])
        (music / 'library.json').write_text(json.dumps({'version': 'test-1', 'tracks': [
            {'id': name, 'file': 'bed.wav', 'name': label, 'use': '', 'duration': 2}
            for name, label in (('bright', '신나는'), ('tense', '긴장되는'), ('proud', '뿌듯한'))]}, ensure_ascii=False), encoding='utf-8')
        self.studio.assembly.bgm_folder = music
        self.studio.set_settings({'videoBgm': True})

        def longer(p):
            for scene in p['scenes']:
                scene['script'] = '[Claude]\n' + '아주 긴 줄이에요 ' * 16
        self.studio.store.mutate(self.pid, longer)
        files, real = [], self.studio.assembly._music

        def kept(*args):
            made = real(*args)
            files.append(made and made['path'].is_file())
            return made
        self.studio.assembly._music = kept
        export, seen = self.rendered()
        self.assertEqual(export['finish']['bgm'], {'id': 'bright', 'name': '신나는', 'arc': [
            {'id': 'bright', 'name': '신나는'}, {'id': 'tense', 'name': '긴장되는'}, {'id': 'proud', 'name': '뿌듯한'}]})
        self.assertEqual(files, [True])
        self.assertEqual(seen[0]['bgmAssetId'], 'bgm')
        # A track the creator picked plays from end to end.
        self.studio.publish.apply(self.pid, {'bgm': 'tense'})
        export, _ = self.rendered()
        self.assertEqual(export['finish']['bgm'], {'id': 'tense', 'name': '긴장되는'})
        # And with the long finish off the picked mood does too.
        self.studio.publish.apply(self.pid, {'bgm': 'auto'})
        self.studio.set_settings({'videoLongform': False})
        export, _ = self.rendered()
        self.assertEqual(export['finish']['bgm'], {'id': 'bright', 'name': '신나는'})
        self.assertEqual(files, [True])

    def test_switched_off_there_are_no_cards(self):
        self.model()
        self.studio.set_settings({'videoLongform': False})
        export, seen = self.rendered()
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']], ['hook', 's1', 's2', 's3'])
        self.assertNotIn('long', export['finish'])
        self.assertNotIn('chapters', export)
        with self.assertRaises(Exception):
            self.studio.set_settings({'videoLongform': 'yes'})

    def test_a_card_that_cannot_be_made_does_not_cost_the_video(self):
        self.model()
        real = longform.write
        self.addCleanup(setattr, longform, 'write', real)

        def write(target, *args, **kwargs):
            if 'chapter-2' in Path(target).name or 'closing' in Path(target).name:
                raise RuntimeError('no room')
            return real(target, *args, **kwargs)
        longform.write = write
        export, seen = self.rendered()
        self.assertEqual([scene['id'] for scene in seen[0]['scenes']],
                         ['hook', 'tease-1', 'tease-2', 'materials', 'chapter-1', 's1', 's2', 'chapter-3', 's3'])
        self.assertEqual(export['finish']['long'], {'chapters': 2, 'models': 1, 'closing': False, 'tease': 2})

    def test_the_build_cut_wears_its_badge_and_falls_back_without_it(self):
        work = self.root / 'work'
        work.mkdir()
        font = prepare_render_font('Pretendard', work / 'fonts')
        cut, cancel = {'kind': 'recording', 'footage': {'path': str(self.built)}}, threading.Event()
        dress = {'badge': longform.build_badge(work / 'badge.png', 34)}
        self.studio.assembly._cut(work / 'dressed.mp4', cut, 2, font, work, cancel, dress)
        self.studio.assembly._cut(work / 'plain.mp4', cut, 2, font, work, cancel)
        self.studio.assembly._cut(work / 'broken.mp4', cut, 2, font, work, cancel, {'badge': work / 'gone.png'})
        frames = {}
        for name in ('dressed', 'plain', 'broken'):
            info = self.studio.media.probe(work / f'{name}.mp4')
            self.assertAlmostEqual(info['duration'], 2, delta=.1, msg=name)
            longform.grab(work / f'{name}.mp4', 1.5, work / f'{name}.png', str(FFMPEG), work)
            with Image.open(work / f'{name}.png') as frame:
                frames[name] = frame.convert('RGB').getpixel((30, 4))
        # The bar has reached the left of the frame's top edge three quarters through; a plain cut has none.
        self.assertGreater(frames['dressed'][0], 200)
        self.assertGreater(frames['dressed'][1], 170)
        self.assertLess(frames['dressed'][2], 140)
        self.assertEqual(frames['plain'], frames['broken'])
        self.assertNotEqual(frames['plain'], frames['dressed'])
        # A scene with no build cut wears nothing.
        project = self.studio.store.get(self.pid)
        part = {'scene': project['scenes'][2], 'cuts': [cut]}
        made = self.studio.assembly._dress(project, part, 3, work, cancel)
        self.assertTrue(made['badge'].is_file())
        self.assertIsNone(self.studio.assembly._dress(project, {'scene': project['scenes'][0], 'cuts': [{'kind': 'file'}]}, 1, work, cancel))


if __name__ == '__main__':
    unittest.main()
