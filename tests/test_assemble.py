import array
import copy
import io
import json
import math
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

from PIL import ImageFont

from studio import ai_router, assemble, fx
from studio.ai import AIError
from studio.assemble import (CARD_FONT_SIZE, CARD_LINES, CARD_MARGIN, CARD_WIDTH, FPS, WIDTH, EpisodeAssembler, frame_slots,
                             scene_timeline, wrap_text)
from studio.fonts import BUNDLED
from studio.media import NVENC, X264, MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, now
from studio.voice import voice_lines

try:
    from ai_fixture import FakeAI as RouterFake
except ImportError:  # run as tests.test_assemble
    from tests.ai_fixture import FakeAI as RouterFake

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
PRETENDARD = BUNDLED / 'Pretendard-Regular.ttf'
# The longest direction in the 11/3 demo episode; drawn on one line it ran off both edges of the frame.
DIRECTION = ('선택한 설정에서 같은 시작 조건으로 공격만 하기와 회피 후 반격을 각각 승리 또는 사망까지 직접 마친다. '
             '최종 기록이 앞선 판단과 충돌하면 선택을 재검토하고 적용 확인도 다시 한다.')


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


class TimelineTest(unittest.TestCase):
    def test_lines_set_the_scene_length_and_captions(self):
        timeline = scene_timeline([
            {'speaker': '하이작', 'text': '기둥 뒤는 안전하겠죠', 'mine': True, 'duration': 1.0},
            {'speaker': '하이작', 'text': '그런데 기둥이 투명해요', 'mine': True, 'duration': None},
            {'speaker': 'Claude', 'text': '투명하게 만들었어요', 'mine': False, 'duration': .8}])
        unvoiced = len('그런데 기둥이 투명해요') / 7
        self.assertAlmostEqual(timeline['duration'], .4 + 1.0 + .3 + unvoiced + .3 + .8 + .4, places=6)
        self.assertEqual([round(c['start'], 3) for c in timeline['captions']], [.4, 1.7, round(2.0 + unvoiced, 3)])
        self.assertEqual(timeline['captions'][2]['text'], 'Claude: 투명하게 만들었어요')
        self.assertEqual(timeline['captions'][0]['text'], '기둥 뒤는 안전하겠죠')
        self.assertEqual(scene_timeline([])['duration'], 3.0)

    def test_frame_slots_cover_the_scene(self):
        slots = frame_slots(4.91, 3)
        self.assertEqual(len(slots), 3)
        self.assertEqual(sum(slots), math.ceil(4.91 * FPS) + 3)
        self.assertLessEqual(max(slots) - min(slots), 3)


class CaptureSecondsTest(unittest.TestCase):
    """How long an automatic cut is filmed. Real run 2026-12-04: every scene spoke for 15 s over an 8 s clip, so the
    finished video showed each clip twice."""
    LINE = '가' * 21  # three seconds at the reading speed the timeline assumes

    def project(self, lines, cuts=('demo',)):
        scene = {**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'script': '\n'.join(['[하이작]', *lines]),
                 'cuts': [{'id': f'c{i}', 'source': source, 'content': '', 'camera': None, 'effects': []}
                          for i, source in enumerate(cuts)]}
        return {'scenes': [scene]}

    def seconds(self, project):
        return EpisodeAssembler(None).capture_seconds(project, 's1')

    def test_a_cut_is_filmed_as_long_as_its_scene_speaks(self):
        # .4 + four lines of 3 s + three gaps of .3 + .4 = 13.7 s on screen; a second of slack, rounded up.
        self.assertEqual(self.seconds(self.project([self.LINE] * 4)), 15)

    def test_a_short_scene_is_still_filmed_for_eight_seconds(self):
        self.assertEqual(self.seconds(self.project(['끝'])), 8)
        self.assertEqual(self.seconds(self.project([])), 8)

    def test_a_long_scene_stops_at_the_capture_limit(self):
        self.assertEqual(self.seconds(self.project([self.LINE] * 12)), 30)

    def test_cuts_that_reach_the_video_share_the_scene(self):
        lines = ['가' * 49] * 4  # 29.7 s on screen
        self.assertEqual(self.seconds(self.project(lines, ('dev', 'demo'))), 16)
        self.assertEqual(self.seconds(self.project(lines, ('dev', 'demo', 'concept'))), 16)  # a storyboard cut takes no time

    def test_voices_that_exist_set_the_length(self):
        project = self.project([self.LINE] * 4)
        project['voice'] = {'lines': {line['key']: {'assetId': 'a', 'duration': 5.0} for line in voice_lines(project)}}
        self.assertEqual(self.seconds(project), 23)  # .4 + 20 + .9 + .4 = 21.7 s


class CardTextTest(unittest.TestCase):
    def width(self, line):
        return ImageFont.truetype(str(PRETENDARD), CARD_FONT_SIZE).getlength(line)

    def test_a_long_direction_wraps_inside_the_frame(self):
        self.assertLessEqual(CARD_WIDTH, WIDTH - 2 * CARD_MARGIN)
        lines = wrap_text(DIRECTION, PRETENDARD, CARD_FONT_SIZE, CARD_WIDTH, CARD_LINES)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(self.width(line) <= CARD_WIDTH for line in lines), lines)
        self.assertEqual(' '.join(lines), DIRECTION)  # broken only at spaces, nothing lost

    def test_a_word_wider_than_the_frame_breaks_between_characters(self):
        lines = wrap_text('가' * 80, PRETENDARD, CARD_FONT_SIZE, CARD_WIDTH, CARD_LINES)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(self.width(line) <= CARD_WIDTH for line in lines), lines)
        self.assertEqual(''.join(lines), '가' * 80)

    def test_text_past_the_line_limit_ends_with_an_ellipsis(self):
        lines = wrap_text(DIRECTION * 20, PRETENDARD, CARD_FONT_SIZE, CARD_WIDTH, CARD_LINES)
        self.assertEqual(len(lines), CARD_LINES)
        self.assertTrue(lines[-1].endswith('…'))
        self.assertTrue(all(self.width(line) <= CARD_WIDTH for line in lines), lines)
        self.assertEqual(wrap_text('', PRETENDARD, CARD_FONT_SIZE, CARD_WIDTH, CARD_LINES), [])


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class EpisodeRenderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.studio.set_settings({'videoFinish': False})  # the plain video; the YouTube finish has tests/test_finish.py

    def make(self, name, args):
        path = self.root / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', *args, str(path)], check=True, capture_output=True)
        return path

    def test_episode_becomes_one_validated_mp4(self):
        recording = self.make('obs 녹화.mp4', ['-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=60:duration=20', '-pix_fmt', 'yuv420p'])
        capture = self.make('capture.mp4', ['-f', 'lavfi', '-i', 'testsrc=size=1920x1080:rate=60:duration=1',
                                            '-f', 'lavfi', '-i', 'sine=frequency=200:sample_rate=48000:duration=1',
                                            '-pix_fmt', 'yuv420p', '-shortest'])
        pid = self.studio.new_project('편', 'script')['id']
        cuts1 = [{'id': 'c1', 'source': 'dev', 'content': '기둥 배치', 'camera': None, 'effects': []},
                 {'id': 'c2', 'source': 'demo', 'content': '기둥 너머 공격', 'camera': 'game', 'effects': []},
                 {'id': 'c3', 'source': 'concept', 'content': '콘티', 'camera': None, 'effects': []}]
        cuts2 = [{'id': 'c4', 'source': 'manual', 'content': '내가 직접 굴러 보기', 'camera': None, 'effects': []}]
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '기둥', 'script': '[하이작]\n기둥 뒤는 안전하겠죠\n[Claude]\n기둥을 세웠어요', 'cuts': cuts1},
                  {**copy.deepcopy(DEFAULT_SCENE), 'id': 's2', 'title': '시연', 'script': '[하이작]\n끝', 'cuts': cuts2}]

        def setup(p):
            p.update(scenes=scenes, production={'scenes': {'s1': {'status': 'done', 'recording': {'path': str(recording)}}}},
                     footage={'cuts': {'c2': {'source': 'capture', 'path': str(capture), 'duration': 1}}})
            p['episode'] = {**p['episode'], 'confirmedAt': now()}
        self.studio.store.mutate(pid, setup)
        lines = voice_lines(self.studio.store.get(pid))
        for line, seconds in ((lines[0], 1.0), (lines[2], .8)):  # the Claude line stays without a voice
            data = self.make(f'{line["key"]}.wav', ['-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={seconds}']).read_bytes()
            self.studio.voice.record(pid, line['key'], io.BytesIO(data), len(data))

        job = self.studio.assembly.start(pid, {})
        for _ in range(3000):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                break
            time.sleep(.05)
        self.assertEqual(state['status'], 'succeeded', state)
        export = state['result']['export']
        path = self.studio.store.resolve_export(pid, export['id'])
        info = self.studio.media.probe(path)
        s1 = .4 + 1.0 + .3 + len('기둥을 세웠어요') / 7 + .4
        s2 = .4 + .8 + .4
        self.assertAlmostEqual(info['duration'], s1 + s2, delta=.15)
        self.assertEqual((info['width'], info['height'], len(info['audioStreams'])), (1920, 1080, 1))
        captions = (Path(state['result']['metadataPath']).parent / 'captions.ass').read_text(encoding='utf-8-sig')
        self.assertEqual(captions.count('Dialogue:'), 3)
        self.assertIn('Claude: 기둥을 세웠어요', captions)
        self.assertEqual(state['result']['missing'], {'voices': 1, 'cuts': 1})
        self.assertTrue(recording.is_file() and capture.is_file())  # sources are only read

    def brightening(self):
        # One second that goes from black to white, so a frame's brightness tells which moment of the clip it is.
        return self.make('brightening.mp4', ['-f', 'lavfi', '-i', "nullsrc=s=320x180:r=30:d=1,geq=lum='255*T':cb=128:cr=128",
                                             '-pix_fmt', 'yuv420p'])

    def brightness(self, clip, at):
        frame = subprocess.run([str(FFMPEG), '-v', 'error', '-ss', str(at), '-i', str(clip), '-frames:v', '1', '-vf', 'scale=32:18',
                                '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], check=True, capture_output=True).stdout
        return sum(frame) / len(frame)

    def fitted(self, cut):
        work = self.root / 'work'
        work.mkdir(exist_ok=True)
        clip = work / 'cut.mp4'
        self.studio.assembly._cut(clip, cut, 3.0, None, work, threading.Event())
        self.assertAlmostEqual(self.studio.media.probe(clip)['duration'], 3.0, delta=.1)
        return [self.brightness(clip, at) for at in (.5, 1.5, 2.9)]

    def test_short_capture_cut_loops(self):
        # A new episode's scene speaks about 15 s over an 8 s clip: half the scene used to be a still picture.
        early, again, late = self.fitted({'kind': 'capture', 'source': 'demo', 'content': '', 'footage': {
            'source': 'capture', 'path': str(self.brightening()), 'media': 'video', 'sceneClip': 's1'}})
        self.assertLess(abs(again - early), 20)   # 1.5 s shows what 0.5 s showed
        self.assertGreater(late - again, 50)      # and the clip is still moving, not held on its last picture

    def test_short_attached_file_still_freezes(self):
        source = str(self.brightening())
        for cut in ({'kind': 'file', 'source': 'manual', 'content': '', 'footage': {'source': 'file', 'path': source, 'media': 'video'}},
                    # a file the creator attached to a demo cut is still their file
                    {'kind': 'capture', 'source': 'demo', 'content': '', 'footage': {'source': 'file', 'path': source, 'media': 'video'}}):
            early, later, late = self.fitted(cut)
            self.assertGreater(later - early, 50, cut)   # past its end it shows its last picture
            self.assertLess(abs(late - later), 20, cut)  # and stays there

    def test_a_scene_nvenc_fails_in_is_made_again_whole_with_libx264(self):
        # Its cuts are joined by copying: a scene of NVENC and libx264 cuts would not decode, so both cuts are made again.
        source = str(self.brightening())
        cut = {'kind': 'file', 'source': 'manual', 'content': '', 'footage': {'source': 'file', 'path': source, 'media': 'video'}}
        work = self.root / 'work'
        work.mkdir()
        real, asked = assemble.h264_args, []

        def h264_args(encoder, crf, speed='veryfast'):
            asked.append(encoder)
            if encoder == NVENC:  # the first cut comes out (made as libx264 would), the second fails
                return real(X264, crf, speed) if asked.count(NVENC) == 1 else ['-c:v', 'no_such_encoder']
            return real(encoder, crf, speed)
        self.studio.media._encoder = NVENC  # as on a PC with an NVIDIA card
        with mock.patch.object(assemble, 'h264_args', h264_args):
            self.studio.assembly._picture(work / 'scene-1.mp4', [cut, cut], 2.0, None, work, threading.Event())
        self.assertEqual(asked, [NVENC, NVENC, X264, X264])
        # Frame for frame the scene a PC without an NVIDIA card makes.
        self.studio.media._encoder = X264
        self.studio.assembly._picture(work / 'scene-2.mp4', [cut, cut], 2.0, None, work, threading.Event())

        def frames(path):
            done = subprocess.run([str(FFMPEG), '-v', 'error', '-xerror', '-i', str(path), '-map', '0:v:0', '-f', 'framemd5', '-'],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            return [line.split(',')[-1] for line in done.stdout.splitlines() if not line.startswith('#')]
        made = frames(work / 'scene-1.mp4')
        self.assertGreaterEqual(len(made), 2 * FPS)
        self.assertEqual(made, frames(work / 'scene-2.mp4'))

    def test_a_placeholder_card_keeps_its_text_inside_the_margins(self):
        work = self.root / 'work'
        work.mkdir()
        font = work / 'fonts' / 'selected.ttf'
        font.parent.mkdir()
        font.write_bytes(PRETENDARD.read_bytes())
        card = work / 'card.mp4'
        cut = {'kind': 'file', 'content': DIRECTION * 20, 'footage': None}  # the full CARD_LINES, each line nearly full
        self.studio.assembly._cut(card, cut, 2 / FPS, font, work, threading.Event())
        luma = subprocess.run([str(FFMPEG), '-v', 'error', '-i', str(card), '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                              check=True, capture_output=True).stdout
        rows = [luma[y * WIDTH:(y + 1) * WIDTH] for y in range(len(luma) // WIDTH)]
        self.assertGreater(max(max(row) for row in rows), 200)  # the white text is drawn
        edges = (max(max(row[:CARD_MARGIN]) for row in rows), max(max(row[-CARD_MARGIN:]) for row in rows),
                 max(max(row) for row in rows[:CARD_MARGIN]), max(max(row) for row in rows[-CARD_MARGIN:]))
        self.assertLess(max(edges), 128, edges)  # only the dark background in the margins on every side

    def test_a_card_prints_percent_signs_as_written(self):
        # drawtext expands '%' sequences by default, so a direction like "체력 50%" used to fail the whole render.
        work = self.root / 'work'
        work.mkdir()
        font = work / 'fonts' / 'selected.ttf'
        font.parent.mkdir()
        font.write_bytes(PRETENDARD.read_bytes())
        card = work / 'card.mp4'
        cut = {'kind': 'file', 'content': '체력 50% · 100%{pts} 남음', 'footage': None}
        self.studio.assembly._cut(card, cut, 2 / FPS, font, work, threading.Event())
        self.assertTrue(card.is_file())


def ai_block(main):
    empty = {'ai': '', 'model': '', 'effort': ''}
    return {'main': main, 'model': '', 'effort': '', 'parts': {p: dict(empty) for p in ai_router.PARTS}}


def sfx_cue(scene, line, at='start'):
    return {'kind': 'sfx', 'scene': scene, 'line': line, 'at': at, 'sound': 'beep'}


class WaitingAI(RouterFake):
    """Answers only when the job is cancelled, as a slow AI that the user stops."""

    def __init__(self):
        super().__init__()
        self.asked = threading.Event()

    def text(self, ai, part, prompt, *, model, effort, output, progress, cancel):
        self.calls.append((ai, part))
        self.asked.set()
        cancel.wait(60)
        raise AIError('작업을 취소했어요.', code='cancelled')


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class EffectsRenderTest(unittest.TestCase):
    """AI 꾸미기 inside the episode render: two scenes (2.3 s and 1.4 s), every line voiced for 0.6 s from 0.4 s."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        # The YouTube finish is off here: these tests count the AI's calls and the renders of the effects alone.
        self.studio.set_settings({'ai': ai_block('gemini'), 'videoFinish': False})
        self.fake = RouterFake(answer={'cues': []})
        previous = ai_router.FAKE
        ai_router.FAKE = self.fake
        self.addCleanup(setattr, ai_router, 'FAKE', previous)
        self.sounds = self.root / 'sfx'
        self.sounds.mkdir()
        self.make('sfx/beep.wav', ['-f', 'lavfi', '-i', 'sine=frequency=2000:sample_rate=48000:duration=0.3', '-c:a', 'pcm_s16le'])
        (self.sounds / 'library.json').write_text(json.dumps({'version': 'test-1', 'sounds': [
            {'id': 'beep', 'file': 'beep.wav', 'name': '삑', 'use': '놀랄 때', 'duration': .3}]}, ensure_ascii=False),
            encoding='utf-8')
        self.studio.assembly.sfx_folder = self.sounds
        self.pid = self.studio.new_project('편', 'script')['id']
        scenes = [{**copy.deepcopy(DEFAULT_SCENE), 'id': 's1', 'title': '시작', 'script': '[하이작]\n첫 줄이에요\n둘째 줄이에요',
                   'cuts': [{'id': 'c1', 'source': 'manual', 'content': '', 'camera': None, 'effects': []}]},
                  {**copy.deepcopy(DEFAULT_SCENE), 'id': 's2', 'title': '끝', 'script': '[하이작]\n셋째 줄이에요',
                   'cuts': [{'id': 'c2', 'source': 'manual', 'content': '', 'camera': None, 'effects': []}]}]

        def setup(p):
            p['scenes'] = scenes
            p['episode'] = {**p['episode'], 'confirmedAt': now()}
        self.studio.store.mutate(self.pid, setup)
        for line in voice_lines(self.studio.store.get(self.pid)):
            self.voice(line['key'], .6)

    def make(self, name, args):
        path = self.root / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', *args, str(path)], check=True, capture_output=True)
        return path

    def voice(self, key, seconds):
        data = self.make(f'voice-{key}-{seconds}.wav',
                         ['-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={seconds}']).read_bytes()
        self.studio.voice.record(self.pid, key, io.BytesIO(data), len(data))

    def switches(self, sound=False, screen=False):
        self.studio.set_settings({'fxSound': sound, 'fxScreen': screen})

    def render(self, data=None):
        job = self.studio.assembly.start(self.pid, data if data is not None else {})
        return self.wait(job)

    def wait(self, job):
        for _ in range(3000):
            state = self.studio.jobs.get(job['id'])
            if state['status'] not in ('queued', 'running'):
                return state
            time.sleep(.05)
        self.fail('the render did not end')

    def rendered(self, data=None):
        state = self.render(data)
        self.assertEqual(state['status'], 'succeeded', state)
        return state['result']['export']

    def path(self, export):
        return self.studio.store.resolve_export(self.pid, export['id'])

    def rms(self, path, start, end):
        """Root mean square of the sound from start to end (seconds), as a share of full scale."""
        raw = subprocess.run([str(FFMPEG), '-v', 'error', '-i', str(path), '-ss', str(start), '-t', str(end - start), '-vn',
                              '-ac', '1', '-ar', '48000', '-f', 's16le', '-'], check=True, capture_output=True).stdout
        samples = array.array('h', raw)
        return math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768

    def capture_render(self, fail=0):
        """Wraps media.render: records what it got, raises on its first `fail` calls (-1: every call)."""
        real, seen = self.studio.media.render, []

        def render(project, *args, **kwargs):
            seen.append(copy.deepcopy(project))
            if fail < 0 or len(seen) <= fail:
                raise RuntimeError('ffmpeg could not draw the effects')
            return real(project, *args, **kwargs)
        self.studio.media.render = render
        return seen

    def stop_capturing(self):
        del self.studio.media.render

    def test_switches_off_asks_nobody_and_writes_no_fx(self):
        self.fake.answer = lambda prompt: self.fail('the AI was asked')
        seen = self.capture_render()
        export = self.rendered()
        self.assertEqual(self.fake.calls, [])
        self.assertNotIn('fx', export)
        project = self.studio.store.get(self.pid)
        self.assertNotIn('fx', project)
        self.assertNotIn('fx', project['exports'][-1])
        self.assertEqual(len(seen), 1)
        self.assertNotIn('fx', seen[0])
        self.assertTrue(all('fx' not in scene for scene in seen[0]['scenes']))

    def test_a_sound_is_heard_where_the_cue_points(self):
        plain = self.path(self.rendered())
        self.assertLess(self.rms(plain, .17, .38), .001)
        self.switches(sound=True)
        self.fake.answer = {'cues': [sfx_cue(1, 0)]}
        export = self.rendered()
        items = export['fx']['items']
        self.assertEqual([(i['kind'], i['label']) for i in items], [('sfx', '삑')])
        self.assertAlmostEqual(items[0]['at'], .15, delta=.02)
        self.assertNotIn('error', export['fx'])
        self.assertGreater(self.rms(self.path(export), .17, .38), .01)
        record = self.studio.store.get(self.pid)['fx']
        self.assertEqual(record['cues'], [sfx_cue(1, 0)])
        self.assertEqual((record['ai'], record['lastError']), ('gemini', None))
        self.assertEqual(len(record['fingerprint']), 40)
        self.assertTrue(record['pickedAt'])

    def test_the_same_script_is_not_asked_twice(self):
        self.switches(sound=True)
        self.fake.answer = {'cues': [sfx_cue(1, 0)]}
        self.rendered()
        again = self.rendered()
        self.assertEqual(len(self.fake.calls), 1)
        self.assertEqual([i['kind'] for i in again['fx']['items']], ['sfx'])  # the remembered pick is used
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][1].update(script='[하이작]\n바뀐 줄이에요'))
        self.rendered()
        self.assertEqual(len(self.fake.calls), 2)
        self.rendered({'fxRefresh': True})
        self.assertEqual(len(self.fake.calls), 3)
        self.rendered({'fxRefresh': 'yes'})  # only exactly true asks again
        self.assertEqual(len(self.fake.calls), 3)

    def test_a_longer_voice_keeps_the_pick(self):
        self.switches(sound=True)
        self.fake.answer = {'cues': [sfx_cue(1, 1)]}
        before = self.rendered()['fx']['items'][0]['at']
        self.voice(voice_lines(self.studio.store.get(self.pid))[0]['key'], 1.2)
        after = self.rendered()['fx']['items'][0]['at']
        self.assertEqual(len(self.fake.calls), 1)
        self.assertAlmostEqual(after - before, .6, delta=.02)

    def test_ai_failure_still_makes_the_video(self):
        self.switches(sound=True, screen=True)
        self.fake.error = AIError('느려요', code='timeout')
        export = self.rendered()
        self.assertGreater(self.studio.media.probe(self.path(export))['duration'], 3)
        # The router puts the AI's name in front of its message; the record keeps the message as it came.
        self.assertEqual(export['fx'], {'items': [], 'error': {'message': 'Gemini: 느려요', 'code': 'timeout'}})
        record = self.studio.store.get(self.pid)['fx']
        self.assertEqual(record['lastError']['code'], 'timeout')
        self.assertEqual((record['cues'], record['fingerprint'], record['ai'], record['pickedAt']), ([], '', '', None))
        self.assertTrue(record['lastError']['at'])
        self.assertEqual(len(self.fake.calls), 1)
        self.rendered()
        self.assertEqual(len(self.fake.calls), 2)

    def test_a_wrong_answer_counts_as_a_failure(self):
        self.switches(screen=True)
        self.fake.answer = {'cues': 'x'}
        export = self.rendered()
        self.assertEqual(export['fx']['error'], {'message': ai_router.WRONG_SHAPE, 'code': 'invalid_output'})
        self.assertEqual(export['fx']['items'], [])
        self.assertTrue(self.path(export).is_file())

    def test_missing_sound_set_leaves_only_the_sounds_out(self):
        self.switches(sound=True, screen=True)
        self.studio.assembly.sfx_folder = self.root / 'empty'
        self.studio.assembly.sfx_folder.mkdir()
        self.fake.answer = {'cues': [{'kind': 'title', 'scene': 1, 'text': '보스 등장'}, sfx_cue(1, 0)]}
        export = self.rendered()
        self.assertEqual([(i['kind'], i['label']) for i in export['fx']['items']], [('title', '보스 등장')])
        self.assertEqual(export['fx']['error'], {'message': '효과음 묶음을 찾지 못했어요.', 'code': 'sfx_missing'})
        self.assertNotIn('beep', self.fake.prompts[0])
        self.assertNotIn('"sounds"', self.fake.prompts[0])
        self.assertIsNone(self.studio.store.get(self.pid)['fx']['lastError'])

    def test_only_sound_on_and_no_set_asks_nobody(self):
        self.switches(sound=True)
        self.studio.assembly.sfx_folder = self.root / 'empty'
        self.studio.assembly.sfx_folder.mkdir()
        self.fake.answer = lambda prompt: self.fail('the AI was asked')
        export = self.rendered()
        self.assertEqual(self.fake.calls, [])
        self.assertEqual(export['fx'], {'items': [], 'error': {'message': '효과음 묶음을 찾지 못했어요.', 'code': 'sfx_missing'}})
        self.assertNotIn('fx', self.studio.store.get(self.pid))

    def test_encode_failure_falls_back_to_no_effects(self):
        self.switches(sound=True, screen=True)
        self.fake.answer = {'cues': [{'kind': 'fade_in'}, sfx_cue(1, 0)]}
        seen = self.capture_render(fail=1)
        export = self.rendered()
        self.assertEqual(len(seen), 2)
        self.assertIn('fx', seen[0])
        self.assertNotIn('fx', seen[1])
        self.assertTrue(all('fx' not in scene for scene in seen[1]['scenes']))
        self.assertEqual(export['fx'], {'items': [], 'error': {'message': '효과를 입히다가 문제가 생겼어요.', 'code': 'fx_encode'}})
        self.assertLess(self.rms(self.path(export), .17, .38), .001)  # the second run left the sound out too
        record = self.studio.store.get(self.pid)['fx']
        self.assertEqual(record['lastError']['code'], 'fx_encode')
        self.assertEqual(record['lastError']['detail'], 'ffmpeg could not draw the effects')  # kept, never shown
        self.assertEqual(record['cues'], [{'kind': 'fade_in'}, sfx_cue(1, 0)])  # the pick is kept for the next press
        self.stop_capturing()
        self.rendered()
        self.assertEqual(len(self.fake.calls), 1)

    def assert_effects_left_out(self, export, detail):
        """The video is made with no effect, the export says so in a sentence, the project keeps the cause."""
        self.assertGreater(self.studio.media.probe(self.path(export))['duration'], 3)
        self.assertEqual(export['fx'], {'items': [], 'error': {'message': '효과 자리를 고르다가 문제가 생겼어요.', 'code': 'failed'}})
        record = self.studio.store.get(self.pid)['fx']
        self.assertEqual((record['cues'], record['fingerprint'], record['ai'], record['pickedAt']), ([], '', '', None))
        self.assertEqual(record['lastError']['code'], 'failed')
        self.assertEqual(record['lastError']['message'], '효과 자리를 고르다가 문제가 생겼어요.')
        self.assertEqual(record['lastError']['detail'], detail)
        self.assertTrue(record['lastError']['at'])

    def test_an_unexpected_error_of_the_ai_still_makes_the_video(self):
        self.switches(sound=True, screen=True)
        self.fake.error = RuntimeError('boom')
        self.assert_effects_left_out(self.rendered(), 'boom')
        self.rendered()
        self.assertEqual(len(self.fake.calls), 2)  # the next press asks again

    def test_an_error_while_placing_still_makes_the_video(self):
        self.switches(sound=True, screen=True)
        self.fake.answer = {'cues': [{'kind': 'fade_in'}, sfx_cue(1, 0)]}
        real = fx.place

        def broken(*args, **kwargs):
            raise KeyError('x' * 400 + 'the end')
        fx.place = broken
        self.addCleanup(setattr, fx, 'place', real)
        self.assert_effects_left_out(self.rendered(), str(KeyError('x' * 400 + 'the end'))[-300:])

    def test_an_unreadable_sound_list_leaves_only_the_sounds_out(self):
        self.switches(sound=True, screen=True)
        (self.sounds / 'library.json').write_text(json.dumps({'version': 'test-1', 'sounds': [
            {'id': 'beep', 'file': 5, 'name': '삑', 'use': '놀랄 때', 'duration': .3}]}), encoding='utf-8')
        self.fake.answer = {'cues': [{'kind': 'title', 'scene': 1, 'text': '보스 등장'}]}
        export = self.rendered()
        self.assertEqual([(i['kind'], i['label']) for i in export['fx']['items']], [('title', '보스 등장')])
        self.assertEqual(export['fx']['error'], {'message': '효과음 묶음을 찾지 못했어요.', 'code': 'sfx_missing'})

    def test_a_scene_picture_that_failed_once_is_made_again(self):
        # The first run's picture of scene 2 fails half-way; the run without effects must make it again, not reuse it.
        self.switches(screen=True)
        self.fake.answer = {'cues': [{'kind': 'fade_in'}]}
        real, calls = self.studio.assembly._picture, []

        def picture(target, *args, **kwargs):
            calls.append(target.name)
            if target.name == 'scene-2.mp4' and calls.count('scene-2.mp4') == 1:
                target.write_bytes(b'half')
                raise RuntimeError('영상 조립에 실패했어요: ' + 'y' * 400 + 'card refused')
            return real(target, *args, **kwargs)
        self.studio.assembly._picture = picture
        export = self.rendered()
        self.assertEqual(calls, ['scene-1.mp4', 'scene-2.mp4', 'scene-2.mp4'])
        self.assertEqual(export['fx'], {'items': [], 'error': {'message': '효과를 입히다가 문제가 생겼어요.', 'code': 'fx_encode'}})
        self.assertGreater(self.studio.media.probe(self.path(export))['duration'], 3)
        detail = self.studio.store.get(self.pid)['fx']['lastError']['detail']
        self.assertEqual(len(detail), 300)
        self.assertTrue(detail.endswith('card refused'))

    def test_cancel_while_the_ai_is_asked_ends_the_job(self):
        self.switches(screen=True)
        waiting = WaitingAI()
        ai_router.FAKE = waiting
        revision = self.studio.store.get(self.pid)['revision']
        job = self.studio.assembly.start(self.pid, {})
        self.assertTrue(waiting.asked.wait(30))
        self.assertEqual(self.studio.jobs.get(job['id'])['message'], 'AI가 효과 자리를 고르고 있어요')
        self.studio.jobs.cancel(job['id'])
        state = self.wait(job)
        self.assertEqual(state['status'], 'cancelled', state)
        project = self.studio.store.get(self.pid)
        self.assertEqual((project['revision'], project['exports']), (revision, []))
        self.assertNotIn('fx', project)

    def test_a_job_that_fails_changes_nothing(self):
        self.switches(screen=True)
        self.fake.answer = {'cues': [{'kind': 'fade_in'}]}
        revision = self.studio.store.get(self.pid)['revision']
        seen = self.capture_render(fail=-1)
        state = self.render()
        self.assertEqual(state['status'], 'failed', state)
        self.assertEqual(len(seen), 2)
        project = self.studio.store.get(self.pid)
        self.assertEqual(project['revision'], revision)
        self.assertNotIn('fx', project)
        self.stop_capturing()
        self.rendered()
        self.assertEqual(len(self.fake.calls), 2)

    def test_screen_effects_reach_the_file(self):
        self.switches(screen=True)
        self.fake.answer = {'cues': [{'kind': 'fade_out'}, {'kind': 'dip', 'scene': 2}, {'kind': 'fade_in'},
                                     {'kind': 'title', 'scene': 1, 'text': '보스 등장'}]}
        state = self.render()
        self.assertEqual(state['status'], 'succeeded', state)
        export = state['result']['export']
        self.assertEqual([i['kind'] for i in export['fx']['items']], ['fade_in', 'title', 'dip', 'fade_out'])
        frame = subprocess.run([str(FFMPEG), '-v', 'error', '-i', str(self.path(export)), '-frames:v', '1', '-vf', 'scale=32:18',
                                '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], check=True, capture_output=True).stdout
        self.assertLess(sum(frame) / len(frame), 16)
        captions = (Path(state['result']['metadataPath']).parent / 'captions.ass').read_text(encoding='utf-8-sig')
        self.assertIn('fxTitle', captions)


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class SoundMixTest(unittest.TestCase):
    """A sound that the scene's end cuts: measured on the voice track _audio writes (the MP4's AAC smears the edge)."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.assembler = EpisodeAssembler(Studio(self.work / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG),
                                                 youtube=FakeYouTube()))
        self.addCleanup(self.assembler.studio.jobs.shutdown)

    def frames(self, path):
        with wave.open(str(path), 'rb') as track:
            self.assertEqual((track.getframerate(), track.getnchannels()), (48000, 2))
            return array.array('h', track.readframes(track.getnframes()))

    def rms(self, samples):
        return math.sqrt(sum(s * s for s in samples) / len(samples))

    def test_a_cut_sound_fades_over_its_last_hundredths(self):
        tone = self.work / 'tone.wav'
        subprocess.run([str(FFMPEG), '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=2000:sample_rate=48000:duration=1',
                        '-c:a', 'pcm_s16le', str(tone)], check=True, capture_output=True)
        timeline = scene_timeline([{'speaker': '하이작', 'text': 'x', 'mine': True, 'duration': .5}])  # 1.3 s
        plain, mixed = self.work / 'plain.wav', self.work / 'mixed.wav'
        self.assembler._audio(plain, timeline, [None], self.work, threading.Event())
        self.assembler._audio(mixed, timeline, [None], self.work, threading.Event(),
                              [{'start': .6, 'path': tone, 'duration': 1.0}])  # would end at 1.6 s
        quiet, track = self.frames(plain), self.frames(mixed)
        self.assertEqual(len(track), len(quiet))
        per_ms = 48 * 2
        last = self.rms(track[-5 * per_ms:])
        before = self.rms(track[-60 * per_ms:-30 * per_ms])
        self.assertGreater(before, 32768 * .02)  # the sound plays at 0.45 of its level up to the fade
        self.assertLess(last, before * .3)


if __name__ == '__main__':
    unittest.main()
