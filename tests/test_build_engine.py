import importlib.metadata
import importlib.util
import unittest
from pathlib import Path, PurePosixPath

APP = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_engine', APP / 'tools' / 'build_engine.py')
build_engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_engine)


class Dist:
    def __init__(self, requires=(), files=(), root=None):
        self.requires, self.files, self.root = list(requires), [PurePosixPath(f) for f in files], root

    def locate_file(self, item):
        return self.root / item


class RequirementsTest(unittest.TestCase):
    def test_names_come_without_versions_and_comments(self):
        text = '# why\nPillow==12.3.0\n\nobsws-python==1.8.0  # obs\npygame-ce>=2.5 ; python_version >= "3.11"\n'
        self.assertEqual(build_engine.required_names(text), ['Pillow', 'obsws-python', 'pygame-ce'])

    def test_the_real_requirements_name_what_the_engine_imports(self):
        names = build_engine.required_names((APP / 'requirements.txt').read_text(encoding='utf-8'))
        self.assertEqual(sorted(name.lower() for name in names), ['certifi', 'obsws-python', 'pillow', 'pygame-ce'])

    def test_a_dependency_only_for_an_extra_is_not_needed(self):
        self.assertEqual(build_engine.needed_name('websocket-client>=1.5'), 'websocket-client')
        self.assertEqual(build_engine.needed_name('tomli (>=2.0.1) ; python_version < "3.11"'), 'tomli')
        self.assertIsNone(build_engine.needed_name('black ; extra == "dev"'))
        self.assertIsNone(build_engine.needed_name("pytest>=7; extra=='test'"))


class DistributionsTest(unittest.TestCase):
    def find(self, installed):
        def find(name):
            if name not in installed:
                raise importlib.metadata.PackageNotFoundError(name)
            return installed[name]
        return find

    def test_dependencies_follow_and_each_package_comes_once(self):
        a, b, c = Dist(['b>=1', 'c']), Dist(['c', 'dev-tool ; extra == "dev"']), Dist()
        found = build_engine.distributions(['a', 'b'], self.find({'a': a, 'b': b, 'c': c}))
        self.assertEqual(found, [a, b, c])

    def test_a_dependency_this_python_does_not_have_is_skipped(self):
        # pip does not install what a marker rules out (tomli on Python 3.11 and later).
        a = Dist(['tomli ; python_version < "3.11"'])
        self.assertEqual(build_engine.distributions(['a'], self.find({'a': a})), [a])

    def test_a_pinned_package_that_is_missing_stops_the_build(self):
        with self.assertRaises(SystemExit) as stopped:
            build_engine.distributions(['pygame-ce'], self.find({}))
        self.assertIn('pygame-ce', str(stopped.exception))

    def test_names_differing_only_in_dashes_and_case_are_one_package(self):
        a, b = Dist(['Web_Socket.Client']), Dist()
        found = build_engine.distributions(['a', 'web-socket-client'], self.find({'a': a, 'Web_Socket.Client': b, 'web-socket-client': b}))
        self.assertEqual(found, [a, b])


class PackageFilesTest(unittest.TestCase):
    def test_caches_and_scripts_are_left_out(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('pkg/__init__.py', 'pkg/__pycache__/__init__.cpython-312.pyc', 'pkg-1.0.dist-info/METADATA'):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text('x', encoding='utf-8')
            dist = Dist(files=['pkg/__init__.py', 'pkg/__pycache__/__init__.cpython-312.pyc', 'pkg-1.0.dist-info/METADATA',
                               '../../Scripts/pkg.exe', 'pkg/gone.py'], root=root)
            found = [relative.as_posix() for _, relative in build_engine.package_files(dist)]
        self.assertEqual(found, ['pkg/__init__.py', 'pkg-1.0.dist-info/METADATA'])


class LeftOutTest(unittest.TestCase):
    def test_only_tk_leaves_the_dll_folder(self):
        for name in ('_tkinter.pyd', 'tcl86t.dll', 'tk86t.dll'):
            self.assertTrue(build_engine.UNUSED_DLLS.match(name), name)
        for name in ('_ssl.pyd', 'libcrypto-3.dll', 'sqlite3.dll', '_ctypes.pyd', 'zlib1.dll', 'tkinter.txt'):
            self.assertFalse(build_engine.UNUSED_DLLS.match(name), name)


if __name__ == '__main__':
    unittest.main()
