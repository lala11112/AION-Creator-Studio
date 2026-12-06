"""The bundled, self-made sound set and the module that loads it."""
import json
import math
from pathlib import Path
import tempfile
import unittest
import wave

import make_sfx
from studio import sfx_library
from studio.sfx_library import SfxLibraryError

APP = Path(__file__).resolve().parents[1]
BUNDLED = APP / 'assets' / 'sfx'
TABLE = [
    ('whoosh1', '휙', '빠르게 지나가거나 화면이 바뀔 때', 0.30, 0.45),
    ('whoosh2', '휘익', '크게 움직이거나 장면이 넘어갈 때', 0.55, 0.80),
    ('pop1', '뿅', '무언가 나타나거나 가볍게 강조할 때', 0.10, 0.25),
    ('pop2', '뽁', '작게 터지거나 사라질 때', 0.08, 0.20),
    ('ding', '띵', '좋은 생각이 났거나 알아챘을 때', 0.70, 1.10),
    ('success', '성공', '해냈을 때, 잘 됐을 때', 0.60, 0.90),
    ('fail', '실패', '틀렸거나 망했을 때', 0.50, 0.80),
    ('click', '딸깍', '버튼을 누르거나 무언가 정했을 때', 0.04, 0.12),
    ('thud', '쿵', '무겁게 떨어지거나 충격이 있을 때', 0.30, 0.50),
    ('riser', '고조', '기대를 끌어올릴 때, 결과 직전', 1.00, 1.50),
    ('sparkle', '반짝', '예쁘거나 새로 생긴 것을 보여 줄 때', 0.50, 0.80),
    ('pickup', '획득', '무언가 얻거나 점수가 오를 때', 0.20, 0.35),
]


def crossings_per_second(samples):
    count = sum(1 for a, b in zip(samples, samples[1:]) if (a < 0) != (b < 0))
    return count * 48000 / len(samples)


def rms(samples):
    return math.sqrt(sum(x * x for x in samples) / len(samples))


def write_wav(path, frames=10):
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes(b'\x00\x00' * frames)


class SoundSetTest(unittest.TestCase):
    def test_bundled_set_loads_with_the_twelve_sounds(self):
        library = sfx_library.load()
        self.assertEqual(library['version'], 'self-made-1')
        self.assertEqual(library['folder'], BUNDLED)
        self.assertEqual([s['id'] for s in library['sounds']], [row[0] for row in TABLE])
        for sound, (sound_id, name, use, _, _) in zip(library['sounds'], TABLE):
            self.assertEqual((sound['name'], sound['use']), (name, use))
            with wave.open(str(BUNDLED / sound['file']), 'rb') as wav:
                real = wav.getnframes() / wav.getframerate()
            self.assertAlmostEqual(sound['duration'], real, delta=0.01, msg=sound_id)

    def test_every_file_has_the_agreed_format(self):
        for sound_id, _, _, shortest, longest in TABLE:
            with self.subTest(sound_id), wave.open(str(BUNDLED / (sound_id + '.wav')), 'rb') as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 48000))
                frames = wav.getnframes()
                self.assertTrue(shortest <= frames / 48000 <= longest, frames / 48000)
                data = memoryview(wav.readframes(frames)).cast('h')
                peak = max(abs(x) for x in data) / 32767
                self.assertTrue(0.78 <= peak <= 0.82, peak)
                self.assertLess(abs(data[0]) / 32767, 0.02)
                self.assertLess(abs(data[-1]) / 32767, 0.02)

    def test_the_generator_is_repeatable(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            make_sfx.write_all(first)
            make_sfx.write_all(second)
            first, second = Path(first), Path(second)
            for sound_id, *_ in TABLE:
                name = sound_id + '.wav'
                made = (first / name).read_bytes()
                self.assertEqual(made, (second / name).read_bytes(), name)
                self.assertEqual(made, (BUNDLED / name).read_bytes(), name)
            library = json.loads((first / 'library.json').read_text(encoding='utf-8'))
            self.assertEqual(library, json.loads((second / 'library.json').read_text(encoding='utf-8')))
            self.assertEqual(library, json.loads((BUNDLED / 'library.json').read_text(encoding='utf-8')))
        self.assertEqual(make_sfx.samples('ding'), make_sfx.samples('ding'))

    def test_sounds_have_their_character(self):
        self.assertLess(crossings_per_second(make_sfx.samples('thud')), 400)
        self.assertGreater(crossings_per_second(make_sfx.samples('sparkle')), 3000)
        ding = make_sfx.samples('ding')
        third = len(ding) // 3
        self.assertLess(rms(ding[-third:]), 0.25 * rms(ding[:third]))
        riser = make_sfx.samples('riser')
        third = len(riser) // 3
        self.assertGreater(rms(riser[-third:]), 2 * rms(riser[:third]))
        pop1 = make_sfx.samples('pop1')
        half = len(pop1) // 2
        self.assertGreater(crossings_per_second(pop1[half:]), crossings_per_second(pop1[:half]))
        pop2 = make_sfx.samples('pop2')
        half = len(pop2) // 2
        self.assertLess(crossings_per_second(pop2[half:]), crossings_per_second(pop2[:half]))

    def test_broken_sets_are_refused(self):
        def sounds(*ids):
            return {'version': 'x', 'sounds': [{'id': i, 'file': i + '.wav', 'name': i, 'use': i, 'duration': 0.1}
                                               for i in ids]}

        cases = {
            'no library.json': None,
            'not JSON': '{not json',
            'no sound': {'version': 'x', 'sounds': []},
            'id twice': sounds('a', 'a'),
            'file missing': sounds('a', 'gone'),
            'file empty': sounds('a', 'empty'),
            'file is text': sounds('a', 'text'),
        }
        for label, library in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                write_wav(folder / 'a.wav')
                (folder / 'empty.wav').write_bytes(b'')
                (folder / 'text.wav').write_text('hello, not a sound', encoding='utf-8')
                if isinstance(library, dict):
                    library = json.dumps(library)
                if library is not None:
                    (folder / 'library.json').write_text(library, encoding='utf-8')
                with self.assertRaises(SfxLibraryError):
                    sfx_library.load(folder)

    def test_a_good_set_in_another_folder_loads(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            write_wav(folder / 'a.wav')
            entry = {'id': 'a', 'file': 'a.wav', 'name': '휙', 'use': '쓸 때', 'duration': 0.0}
            (folder / 'library.json').write_text(json.dumps({'version': 'v', 'sounds': [entry]}), encoding='utf-8')
            self.assertEqual(sfx_library.load(folder), {'version': 'v', 'folder': folder, 'sounds': [entry]})


if __name__ == '__main__':
    unittest.main()
