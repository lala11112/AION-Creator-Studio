import copy
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from studio.media import MediaEngine
from studio.server import Studio
from studio.store import DEFAULT_SCENE, Invalid
from studio.voice import line_key, voice_lines

FFMPEG = Path(shutil.which('ffmpeg') or r'C:\ffmpeg\bin\ffmpeg.exe')
SCRIPT = '[하이작]\n기둥 뒤는 안전하겠죠\n이번엔 진짜예요\n[Claude]\n기둥을 세웠어요'


class FakeAI:
    provider = 'codex'

    def status(self):
        return {'available': True}


class FakeYouTube:
    def status(self):
        return {'connected': False}


def scene(sid, script):
    return {**copy.deepcopy(DEFAULT_SCENE), 'id': sid, 'title': sid, 'script': script, 'cuts': []}


@unittest.skipUnless(FFMPEG.is_file(), 'real FFmpeg is required')
class VoiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.studio = Studio(self.root / 'data', ai=FakeAI(), media=MediaEngine(ffmpeg=FFMPEG), youtube=FakeYouTube())
        self.addCleanup(self.studio.jobs.shutdown)
        self.pid = self.studio.new_project('편', 'script')['id']
        self.studio.store.mutate(self.pid, lambda p: p.update(scenes=[scene('s1', SCRIPT), scene('s2', '[하이작]\n끝')]))

    def audio(self, name, seconds=1.2):
        path = self.root / name
        subprocess.run([str(FFMPEG), '-v', 'error', '-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={seconds}',
                        *(['-c:a', 'libopus'] if name.endswith('.webm') else []), str(path)], check=True, capture_output=True)
        return path.read_bytes()

    def test_lines_follow_the_script_and_keys_change_with_the_text(self):
        lines = voice_lines(self.studio.store.get(self.pid))
        self.assertEqual([(l['sceneId'], l['speaker'], l['text'], l['mine']) for l in lines], [
            ('s1', '하이작', '기둥 뒤는 안전하겠죠', True), ('s1', '하이작', '이번엔 진짜예요', True),
            ('s1', 'Claude', '기둥을 세웠어요', False), ('s2', '하이작', '끝', True)])
        self.assertEqual(lines[0]['key'], line_key('s1', '하이작', '기둥 뒤는 안전하겠죠', 0))
        self.assertNotEqual(line_key('s1', '하이작', '기둥 뒤는 안전하겠죠', 0), line_key('s1', '하이작', '기둥 뒤는 안전할까요', 0))
        self.assertTrue(all(l['voice'] is None for l in lines))

    def test_recording_becomes_a_wav_asset_with_its_length(self):
        key = voice_lines(self.studio.store.get(self.pid))[0]['key']
        data = self.audio('take.webm', 1.2)
        project = self.studio.voice.record(self.pid, key, io.BytesIO(data), len(data))
        record = project['voice']['lines'][key]
        self.assertEqual(record['source'], 'record')
        self.assertAlmostEqual(record['duration'], 1.2, delta=.1)
        asset = next(a for a in project['assets'] if a['id'] == record['assetId'])
        self.assertTrue(asset['relativePath'].endswith('.wav'))
        self.assertEqual(voice_lines(project)[0]['voice']['assetId'], record['assetId'])

    def test_edited_line_no_longer_uses_the_old_recording(self):
        first, second = [l['key'] for l in voice_lines(self.studio.store.get(self.pid))[:2]]
        data = self.audio('take.wav')
        self.studio.voice.record(self.pid, first, io.BytesIO(data), len(data))
        self.studio.voice.record(self.pid, second, io.BytesIO(data), len(data))
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script=SCRIPT.replace('안전하겠죠', '안전할까요')))
        lines = voice_lines(self.studio.store.get(self.pid))
        self.assertIsNone(lines[0]['voice'])  # rewritten line: record again
        self.assertIsNotNone(lines[1]['voice'])  # untouched line keeps its take

    def test_inserting_a_line_keeps_the_other_takes(self):
        # Review finding: keys carried the line's position, so one inserted line orphaned every take below it.
        keys = [l['key'] for l in voice_lines(self.studio.store.get(self.pid))]
        data = self.audio('take.wav')
        for key in keys[1:3]:
            self.studio.voice.record(self.pid, key, io.BytesIO(data), len(data))
        self.studio.store.mutate(self.pid, lambda p: p['scenes'][0].update(script='[하이작]\n새로 넣은 첫 줄\n' + SCRIPT.split('\n', 1)[1]))
        lines = voice_lines(self.studio.store.get(self.pid))
        self.assertIsNone(lines[0]['voice'])
        self.assertEqual([l['key'] for l in lines[2:4]], keys[1:3])
        self.assertTrue(all(l['voice'] for l in lines[2:4]))
        twice = voice_lines({'scenes': [scene('d', '[하이작]\n네\n네')]})
        self.assertNotEqual(twice[0]['key'], twice[1]['key'])

    def test_bad_recordings_are_refused(self):
        key = voice_lines(self.studio.store.get(self.pid))[0]['key']
        with self.assertRaises(Invalid):
            self.studio.voice.record(self.pid, 'no-such-line', io.BytesIO(b'x' * 10), 10)
        short = self.audio('short.wav', .1)
        with self.assertRaises(Invalid):
            self.studio.voice.record(self.pid, key, io.BytesIO(short), len(short))
        with self.assertRaises(Invalid):
            self.studio.voice.record(self.pid, key, io.BytesIO(b'not audio at all'), 16)

    def test_put_cannot_change_voice(self):
        key = voice_lines(self.studio.store.get(self.pid))[0]['key']
        data = self.audio('take.wav')
        project = self.studio.voice.record(self.pid, key, io.BytesIO(data), len(data))
        edited = copy.deepcopy(project)
        edited['voice'] = {'lines': {}}
        saved = self.studio.store.save(self.pid, edited, project['revision'])
        self.assertIn(key, saved['voice']['lines'])


if __name__ == '__main__':
    unittest.main()
