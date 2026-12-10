"""The Shorts edit of a game filmed upright (studio/shorts.py) and the editor-window film it shows (studio/winshot.py)."""
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from studio import shorts, winshot
from studio.media import NVENC, X264

FFMPEG = shutil.which('ffmpeg')


def plan(folder, scenes=3, dev=True):
    lines = [{'speaker': '하이작', 'text': '빈 화면에 섬부터 띄우고 점프해 보자.', 'mine': True},
             {'speaker': 'Claude', 'text': '한 번으론 모자라요. 두 번 점프를 넣을게요.', 'mine': False}]
    return {'words': '3D 게임, 딸깍\n한 번에 완성', 'topic': '별을 모으는 3D 게임', 'series': '별 모으기', 'creator': '하이작',
            'tests': 9, 'bgm': None, 'sounds': {}, 'mascot': None,
            'scenes': [{'title': f'장면 {i + 1}', 'tall': str(folder / f'tall{i}.mp4'),
                        'dev': str(folder / 'dev.mp4') if dev and i < scenes - 1 else None, 'tests': 3 + i,
                        'lines': lines if i < scenes - 1 else []} for i in range(scenes)]}


class TimelineTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path('clips')
        self.plan = plan(self.folder)
        self.lengths = {scene['tall']: 9.0 for scene in self.plan['scenes']} | {str(self.folder / 'dev.mp4'): 40.0}

    def test_result_first_then_rewind_click_builds_highlights_and_the_closing_card(self):
        parts = shorts.timeline(self.plan, self.lengths)
        self.assertEqual([p['kind'] for p in parts],
                         ['hook', 'rewind', 'click', 'build', 'build', 'highlight', 'highlight', 'highlight', 'end'])
        # One part follows the other with no gap.
        for before, after in zip(parts, parts[1:]):
            self.assertAlmostEqual(before['start'] + before['length'], after['start'], places=2)
        # The opening and the highlights come from the finished game: the last scene's clip.
        last = self.plan['scenes'][-1]['tall']
        self.assertEqual({p['source'] for p in parts if p['kind'] in ('hook', 'highlight', 'end')}, {last})
        self.assertEqual([p['scene'] for p in parts if p['kind'] == 'build'], [0, 1])

    def test_no_part_reads_past_the_end_of_its_clip(self):
        for part in shorts.timeline(self.plan, self.lengths):
            if part['kind'] in ('hook', 'highlight'):
                self.assertLessEqual(part['at'] + part['length'] * part.get('speed', 1), 9.0 + 1e-6)
                self.assertGreaterEqual(part['at'], 0)

    def test_a_build_part_lasts_as_long_as_its_lines_take_to_read_within_bounds(self):
        builds = [p for p in shorts.timeline(self.plan, self.lengths) if p['kind'] == 'build']
        for part in builds:
            self.assertGreaterEqual(part['length'], shorts.BUILD[0])
            self.assertLessEqual(part['length'], shorts.BUILD[1])

    def test_usable_needs_an_upright_clip_for_every_scene(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            made = plan(folder)
            self.assertFalse(shorts.usable(made))
            for scene in made['scenes']:
                Path(scene['tall']).write_bytes(b'x')
            self.assertTrue(shorts.usable(made))
            self.assertFalse(shorts.usable({**made, 'scenes': made['scenes'][:1]}))
            self.assertFalse(shorts.usable(None))

    def test_the_editor_film_is_fast_forwarded_to_end_where_the_scene_came_to_be(self):
        part = next(p for p in shorts.timeline(self.plan, self.lengths) if p['kind'] == 'build')
        inputs, graph = shorts.footage_command(part, self.plan, self.lengths)
        self.assertIn(str(self.folder / 'dev.mp4'), inputs)
        speed = 40.0 / part['length']
        self.assertIn(f'setpts=PTS/{speed:.4f}', graph)
        # A film far longer than the fastest fast-forward shows its end, not its start.
        long = {**self.lengths, str(self.folder / 'dev.mp4'): 600.0}
        inputs, graph = shorts.footage_command(part, self.plan, long)
        self.assertIn(f'setpts=PTS/{shorts.LAPSE_FASTEST:.4f}', graph)
        start = float(inputs[inputs.index(str(self.folder / 'dev.mp4')) - 2])
        self.assertAlmostEqual(start, 600.0 - part['length'] * shorts.LAPSE_FASTEST, places=2)

    def test_a_scene_with_no_editor_film_fills_the_screen_with_the_game(self):
        bare = plan(self.folder, dev=False)
        part = next(p for p in shorts.timeline(bare, self.lengths) if p['kind'] == 'build')
        inputs, graph = shorts.footage_command(part, bare, self.lengths)
        self.assertNotIn('overlay', graph)

    def test_sounds_fall_on_the_moments_they_belong_to(self):
        parts = shorts.timeline(self.plan, self.lengths)
        for part in parts:
            if part['kind'] == 'build':
                part.update(lines=self.plan['scenes'][part['scene']]['lines'], tests=3)
        events = shorts.sound_events(parts)
        self.assertEqual(events[0][:2], (0.0, 'thud'))
        click = next(p for p in parts if p['kind'] == 'click')
        self.assertIn((click['start'] + shorts.PRESS, 'click', 1.0), events)
        self.assertEqual(sum(1 for _, name, _ in events if name == 'ding'), 2)
        self.assertTrue(all(0 <= at <= parts[-1]['start'] + parts[-1]['length'] for at, _, _ in events))


class BeatTest(unittest.TestCase):
    def test_cuts_move_onto_the_beat_and_stay_in_order(self):
        folder = Path('clips')
        made = plan(folder)
        lengths = {scene['tall']: 9.0 for scene in made['scenes']} | {str(folder / 'dev.mp4'): 40.0}
        parts = shorts.timeline(made, lengths)
        moved = shorts.on_beat(parts, (.48, .04))
        self.assertEqual([p['kind'] for p in moved], [p['kind'] for p in parts])
        for before, after in zip(moved, moved[1:]):
            self.assertAlmostEqual(before['start'] + before['length'], after['start'], places=2)
            self.assertAlmostEqual((after['start'] - .04) / .48, round((after['start'] - .04) / .48), places=1)
        for was, now in zip(parts, moved):
            self.assertGreaterEqual(now['length'], was['length'] * .6 - 1e-6)
        self.assertIs(shorts.on_beat(parts, None), parts)

    @unittest.skipUnless(FFMPEG, 'ffmpeg is needed to make a sound')
    def test_a_steady_click_is_found_as_the_beat_and_silence_is_not(self):
        with tempfile.TemporaryDirectory() as temp:
            click = Path(temp) / 'click.wav'
            subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i',
                            "aevalsrc='sin(2*PI*880*t)*lt(mod(t+0.3,0.5),0.04)':d=30:s=22050", str(click)], check=True)
            period, first = shorts.beat_of(click, FFMPEG)
            self.assertAlmostEqual(period, .5, delta=.004)
            self.assertAlmostEqual(first % .5, .2, delta=.05)
            quiet = Path(temp) / 'quiet.wav'
            subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=22050:cl=mono', '-t', '20', str(quiet)], check=True)
            self.assertIsNone(shorts.beat_of(quiet, FFMPEG))
            self.assertIsNone(shorts.beat_of(Path(temp) / 'none.wav', FFMPEG))


class DrawingTest(unittest.TestCase):
    def test_balanced_lines_break_at_a_sentence_or_evenly(self):
        font = shorts._font(50, 'Bold')
        self.assertEqual(shorts.balanced('한 번으론 모자라요. 두 번 점프를 넣을게요.', font, 720), ['한 번으론 모자라요.', '두 번 점프를 넣을게요.'])
        lines = shorts.balanced('빈 화면에 섬부터 띄우고 점프해 보자 그리고 또 달려 보자', font, 520)
        self.assertGreater(len(lines), 1)
        self.assertGreater(len(lines[-1].split()), 1)

    def test_every_part_draws_a_frame_of_the_right_size_without_a_mascot(self):
        folder = Path('clips')
        made = plan(folder)
        lengths = {scene['tall']: 9.0 for scene in made['scenes']} | {str(folder / 'dev.mp4'): 40.0}
        parts = shorts.timeline(made, lengths)
        for part in parts:
            if part['kind'] == 'build':
                part.update(lines=made['scenes'][part['scene']]['lines'], tests=5)
        stage = shorts.Stage(made, parts)
        for part in parts:
            for moment in (0, part['length'] / 2, part['length'] - .01):
                frame = stage.frame(part['start'] + moment)
                self.assertEqual((frame.size, frame.mode), ((shorts.W, shorts.H), 'RGBA'))
        # Something is drawn: the middle of the opening carries its words.
        self.assertIsNotNone(stage.frame(1.2).getbbox())


@unittest.skipUnless(FFMPEG, 'ffmpeg is needed to make a video')
class MakeTest(unittest.TestCase):
    def test_make_writes_an_upright_video_with_sound_as_long_as_its_parts(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            made = plan(folder)
            for scene in made['scenes']:
                subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=270x480:r=30:d=9', '-c:v', 'libx264',
                                '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', scene['tall']], check=True)
            subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x180:r=30:d=6', '-c:v', 'libx264',
                            '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', str(folder / 'dev.mp4')], check=True)

            def probe(path):
                out = subprocess.run([shutil.which('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                      str(path)], capture_output=True, text=True, check=True)
                return float(out.stdout.strip())
            seen = []
            result = shorts.make(made, folder / 'out' / 'shorts.mp4', folder / 'work', FFMPEG, probe, lambda f, m=None: seen.append(f),
                                 threading.Event())
            streams = subprocess.run([shutil.which('ffprobe'), '-v', 'error', '-show_entries', 'stream=codec_type,width,height', '-of',
                                      'csv=p=0', str(folder / 'out' / 'shorts.mp4')], capture_output=True, text=True, check=True).stdout
            self.assertIn('video,1080,1920', streams)
            self.assertIn('audio', streams)
            self.assertAlmostEqual(probe(folder / 'out' / 'shorts.mp4'), result['duration'], delta=.2)
            self.assertEqual(seen[-1], 1)

    def test_nvenc_failing_at_the_last_step_makes_the_shorts_again_with_libx264(self):
        # The parts are joined by copying, so a second try makes every part again with the one encoder.
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            made = plan(folder, scenes=2)
            for scene in made['scenes']:
                subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=270x480:r=30:d=9', '-c:v', 'libx264',
                                '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', scene['tall']], check=True)
            subprocess.run([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x180:r=30:d=6', '-c:v', 'libx264',
                            '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', str(folder / 'dev.mp4')], check=True)

            def probe(path):
                out = subprocess.run([shutil.which('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                      str(path)], capture_output=True, text=True, check=True)
                return float(out.stdout.strip())
            real, asked = shorts.h264_args, []

            def h264_args(encoder, crf, speed='veryfast'):
                asked.append((encoder, crf))
                if encoder == NVENC:  # the parts come out (as libx264 would make them), the finished Shorts does not
                    return ['-c:v', 'no_such_encoder'] if crf == 17 else real(X264, crf, 'ultrafast')
                return real(encoder, crf, speed)
            with mock.patch.object(shorts, 'h264_args', h264_args):
                result = shorts.make(made, folder / 'out' / 'shorts.mp4', folder / 'work', FFMPEG, probe, None, threading.Event(),
                                     NVENC)
            parts = len(result['parts'])
            self.assertEqual(asked, [(NVENC, 14)] * parts + [(NVENC, 17)] + [(X264, 14)] * parts + [(X264, 17)])
            self.assertAlmostEqual(probe(folder / 'out' / 'shorts.mp4'), result['duration'], delta=.2)
            self.assertIn(b'x264 - core', (folder / 'out' / 'shorts.mp4').read_bytes())


class WindowLapseTest(unittest.TestCase):
    def test_a_picture_is_fitted_whole_into_the_film_frame(self):
        self.assertEqual(winshot.fit(Image.new('RGB', (2560, 1400), 'red')).size, winshot.SIZE)
        self.assertEqual(winshot.fit(Image.new('RGB', (800, 1400), 'red')).size, winshot.SIZE)

    @unittest.skipUnless(FFMPEG, 'ffmpeg is needed to make a video')
    def test_a_changing_window_becomes_a_film_and_a_still_one_does_not(self):
        with tempfile.TemporaryDirectory() as temp:
            shades = iter(range(0, 250, 5))

            def changing(hwnd):
                return Image.new('RGB', (640, 360), (next(shades, 250),) * 3)
            lapse = winshot.WindowLapse(temp, Path(temp) / 'a' / 'dev.mp4', FFMPEG, grabber=changing, window=lambda root: 1, every=.01)
            started = lapse.start()
            self.assertTrue(started['lapse'])
            while lapse.frames < winshot.SHORTEST + 3:
                threading.Event().wait(.02)
            stopped = lapse.stop(started)
            self.assertTrue(Path(stopped['path']).is_file())
            self.assertGreaterEqual(stopped['frames'], winshot.SHORTEST)
            still = winshot.WindowLapse(temp, Path(temp) / 'b.mp4', FFMPEG, grabber=lambda hwnd: Image.new('RGB', (640, 360), 'grey'),
                                       window=lambda root: 1, every=.01)
            started = still.start()
            threading.Event().wait(.3)
            stopped = still.stop(started)
            self.assertIsNone(stopped['path'])
            self.assertIn('바뀌지', stopped['error'])
            self.assertFalse((Path(temp) / 'b.mp4').exists())

    def test_no_editor_window_is_said_plainly(self):
        lapse = winshot.WindowLapse('nowhere', 'x.mp4', window=lambda root: None)
        with self.assertRaises(winshot.Invalid):
            lapse.start()
        with self.assertRaises(winshot.Invalid):
            lapse.check()


if __name__ == '__main__':
    unittest.main()
