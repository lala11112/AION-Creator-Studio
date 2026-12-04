import copy
import io
import math
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import ImageFont

from studio.assemble import (CARD_FONT_SIZE, CARD_LINES, CARD_MARGIN, CARD_WIDTH, FPS, WIDTH, EpisodeAssembler, frame_slots,
                             scene_timeline, wrap_text)
from studio.fonts import BUNDLED
from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, now
from studio.voice import voice_lines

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


if __name__ == '__main__':
    unittest.main()
