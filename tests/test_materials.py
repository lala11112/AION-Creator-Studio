import os
import tempfile
import time
import unittest
from pathlib import Path

from studio.materials import check_folder, cut_code, for_prompt, line_code, list_materials, match, parse_code
from studio.store import Invalid


def touch(path, age=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'x')
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


class MaterialsFolderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / '자료'
        self.folder.mkdir()

    def test_lists_media_newest_first_and_skips_the_rest(self):
        touch(self.folder / 'old.mp4', age=300)
        touch(self.folder / '노트북' / 'S1-C1 화면.mov', age=100)
        touch(self.folder / 'shot.png', age=10)
        touch(self.folder / '목소리.m4a', age=50)
        for skipped in ('notes.txt', '.hidden.mp4', '~$temp.mp4', 'desktop.ini', 'a/b/c/too-deep.mp4'):
            touch(self.folder / skipped)
        items, total = list_materials(str(self.folder))
        self.assertEqual([m['name'] for m in items], ['shot.png', '목소리.m4a', 'S1-C1 화면.mov', 'old.mp4'])
        self.assertEqual(total, 4)
        self.assertEqual([m['kind'] for m in items], ['image', 'audio', 'video', 'video'])
        self.assertEqual(items[2]['relative'], '노트북/S1-C1 화면.mov')

    def test_links_inside_the_folder_are_not_followed(self):
        outside = Path(self.temp.name) / 'outside'
        touch(outside / 'secret.mp4')
        try:
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.folder / 'link'))
        except (ImportError, OSError):
            self.skipTest('junctions need Windows')
        touch(self.folder / 'mine.mp4')
        self.assertEqual([m['name'] for m in list_materials(str(self.folder))[0]], ['mine.mp4'])

    def test_folder_checks(self):
        for bad in ('', r'\\nas\share', '//nas/share', 'relative', str(self.folder / 'missing')):
            with self.assertRaises(Invalid, msg=bad):
                check_folder(bad)
        self.assertEqual(check_folder(str(self.folder)), self.folder)

    def test_limit_keeps_the_newest(self):
        for i in range(5):
            touch(self.folder / f'{i}.mp4', age=i * 10)
        items, total = list_materials(str(self.folder), limit=2)
        self.assertEqual(([m['name'] for m in items], total), (['0.mp4', '1.mp4'], 5))


class CodeTest(unittest.TestCase):
    def test_codes_parse_in_many_spellings(self):
        cases = {'S2-C1 엑셀 화면.mp4': ('cut', 2, 1), 's02_c01.png': ('cut', 2, 1), 'S12C3.mov': ('cut', 12, 3),
                 '장면2-컷1.mp4': ('cut', 2, 1), '장면 2 컷 10.jpg': ('cut', 2, 10), 'S2-L3.m4a': ('line', 2, 3),
                 '장면2 대사3.wav': ('line', 2, 3), 'S2-C1': ('cut', 2, 1)}
        for name, expected in cases.items():
            self.assertEqual(parse_code(name), expected, name)
        for name in ('Screen.mp4', 'S2-C1234.mp4', 'IMG_0001.jpg', 'S2.mp4', 'xS2-C1.mp4'):
            self.assertIsNone(parse_code(name), name)
        self.assertEqual((cut_code(2, 1), line_code(3, 4)), ('S2-C1', 'S3-L4'))

    def test_match_newest_file_per_code_and_kind(self):
        items = [{'name': 'S1-C1 new.png', 'kind': 'image', 'path': 'new'},
                 {'name': 'S1-C1 old.mp4', 'kind': 'video', 'path': 'old'},
                 {'name': 'S1-C2.m4a', 'kind': 'audio', 'path': 'wrong kind for a cut'},
                 {'name': 'S1-L1.m4a', 'kind': 'audio', 'path': 'take'},
                 {'name': 'S1-L2.mp4', 'kind': 'video', 'path': 'wrong kind for a line'},
                 {'name': 'S2-C1.mp4', 'kind': 'video', 'path': 'filled'}]
        plan = [{'cutId': 'a', 'kind': 'file', 'sceneNo': 1, 'cutNo': 1, 'footage': None},
                {'cutId': 'b', 'kind': 'file', 'sceneNo': 1, 'cutNo': 2, 'footage': None},
                {'cutId': 'c', 'kind': 'file', 'sceneNo': 2, 'cutNo': 1, 'footage': {'path': 'x'}},
                {'cutId': 'd', 'kind': 'capture', 'sceneNo': 3, 'cutNo': 1, 'footage': None}]
        lines = [{'key': 'k1', 'sceneNo': 1, 'lineNo': 1, 'voice': None},
                 {'key': 'k2', 'sceneNo': 1, 'lineNo': 2, 'voice': None},
                 {'key': 'k3', 'sceneNo': 1, 'lineNo': None, 'voice': None}]
        found = match(plan, lines, items)
        self.assertEqual({k: v['path'] for k, v in found['cuts'].items()}, {'a': 'new'})
        self.assertEqual({k: v['path'] for k, v in found['lines'].items()}, {'k1': 'take'})

    def test_prompt_lists_pictures_with_ids(self):
        items = [{'relative': 'a.mp4', 'kind': 'video', 'duration': 12.34, 'path': 'A'},
                 {'relative': 'b.m4a', 'kind': 'audio', 'duration': 3, 'path': 'B'},
                 {'relative': 'c.png', 'kind': 'image', 'duration': None, 'path': 'C'}]
        listed, ids = for_prompt(items)
        self.assertEqual(listed, [{'id': 'm1', 'name': 'a.mp4', 'kind': 'video', 'seconds': 12.3},
                                  {'id': 'm2', 'name': 'c.png', 'kind': 'image'}])
        self.assertEqual({k: v['path'] for k, v in ids.items()}, {'m1': 'A', 'm2': 'C'})


if __name__ == '__main__':
    unittest.main()
