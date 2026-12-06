import json
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from studio import pygame_game, pygame_runner
from studio.media import MediaEngine
from studio.pygame_game import (FAILED, GAME_FILE, KEEP_VERSIONS, add_summary, change_id, check_game, drop_summary, film_game,
                                game_folder, game_title, keep_version, play_game, read_game, restore_version, summaries,
                                write_game)

APP = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'pygame'
MEDIA = MediaEngine()
HAS_FFMPEG = Path(MEDIA.ffmpeg).is_file() and Path(MEDIA.ffprobe).is_file()
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

TEXT_GAME = '''
import pygame

TITLE = "글자"


class Game:
    def __init__(self, scene=None):
        self.x = 0

    def update(self, dt, keys):
        self.x += 1

    def draw(self, screen):
        screen.fill((0, 0, 0))
        box = text(screen, "점프", (10, 10))
        lit = 0
        for x in range(box.left, box.right):
            for y in range(box.top, box.bottom):
                if screen.get_at((x, y))[0] > 0:
                    lit += 1
        if box.width < 20 or lit < 30:
            raise RuntimeError("text drew nothing")
        pygame.draw.rect(screen, (255, 0, 0), (200 + self.x, 200, 10, 10))


def demo(scene, t):
    return set()
'''

LOOP_GAME = '''
import pygame

TITLE = "무한"


class Game:
    def __init__(self, scene=None):
        self.x = 0

    def update(self, dt, keys):
        while True:
            self.x += 1

    def draw(self, screen):
        pass


def demo(scene, t):
    return set()
'''

OPEN_GAME = '''
import pygame

TITLE = "열기"
open("pwned.txt", "w").write("x")


class Game:
    def __init__(self, scene=None):
        pass

    def update(self, dt, keys):
        pass

    def draw(self, screen):
        pass


def demo(scene, t):
    return set()
'''

GUARD_PROBE = textwrap.dedent('''
    import importlib, socket, subprocess, sys
    from studio.pygame_runner import install_guard
    install_guard(None)
    results = {}
    tries = {
        'open': lambda: open('probe.txt', 'w'),
        'socket': lambda: socket.socket(),
        'subprocess': lambda: subprocess.Popen(['cmd', '/c', 'echo']),
        'import': lambda: importlib.import_module('ctypes'),
    }
    for name, attempt in tries.items():
        try:
            attempt()
            results[name] = 'allowed'
        except PermissionError:
            results[name] = 'blocked'
        except Exception as exc:
            results[name] = type(exc).__name__
    print(repr(results))
''')


# Reaches pygame the way the 12-06 review did (a match pattern reads text's closure and globals), then tries every file
# entry point pygame has. Run with the reader switched off: only the runner's second layer stands in the way.
REACH_GAME = '''
import sys
import json
import pygame

TITLE = "reach"
seen = {}
match text:
    case object(__closure__=cells, __globals__=names):
        seen["closure"] = sorted(type(c.cell_contents).__name__ for c in cells or ())
        seen["globals"] = sorted(k for k in names if k != "__builtins__")
image = sys.modules["pygame.image"]
surface = pygame.Surface((4, 4))
attempts = {
    "image.save": lambda: image.save(surface, "pwned.png"),
    "image.save outside": lambda: image.save(surface, OUTSIDE),
    "image.load": lambda: image.load(FONT),
    "image.load_basic": lambda: image.load_basic(FONT),
    "imageext.save_extended": lambda: sys.modules["pygame.imageext"].save_extended(surface, "pwned.png"),
    "font.Font": lambda: sys.modules["pygame.font"].Font(FONT, 12),
    "pygame.Font": lambda: pygame.Font(FONT, 12),
    "sysfont.SysFont": lambda: sys.modules["pygame.sysfont"].SysFont("arial", 12),
    "mixer.Sound": lambda: pygame.mixer.Sound(FONT),
    "music.load": lambda: sys.modules["pygame.mixer_music"].load(FONT),
    "cursors.load_xbm": lambda: sys.modules["pygame.cursors"].load_xbm(FONT, FONT),
    "importlib.reload": lambda: sys.modules["importlib"].reload(image),
    "_imp.create_dynamic": lambda: sys.modules["_imp"].create_dynamic(image.__spec__),
}
done = {}
for name, attempt in attempts.items():
    try:
        attempt()
        done[name] = "ran"
    except PermissionError:
        done[name] = "blocked"
    except Exception as error:
        done[name] = type(error).__name__
seen["attempts"] = done
seen["same stub"] = sys.modules["pygame.system"].get_pref_path is image.save
print("PROBE " + json.dumps(seen))


class Game:
    def __init__(self, scene=None):
        self.x = 0

    def update(self, dt, keys):
        self.x += 1

    def draw(self, screen):
        pygame.draw.rect(screen, (255, 0, 0), (self.x, 0, 10, 10))


def demo(scene, t):
    return set()
'''

DISARM_SCAN = textwrap.dedent('''
    import importlib, sys
    import pygame
    from studio import pygame_runner
    originals = [getattr(sys.modules[m], n) for m, names in pygame_runner.FILE_FUNCTIONS.items() if m in sys.modules
                 for n in names if hasattr(sys.modules[m], n)]
    assert len(originals) > 20, len(originals)
    pygame_runner._disarm()
    found = sorted({(name, key) for name, module in list(sys.modules.items())
                    for key, value in list(getattr(module, '__dict__', {}).items()) if any(value is o for o in originals)})
    print(found)
''')


def run_without_reader(folder):
    skip_reader = ('import sys\nfrom unittest import mock\nfrom studio import pygame_runner\n'
                   'with mock.patch.object(pygame_runner, "check_source", return_value=[]):\n'
                   '    pygame_runner.main(sys.argv[1:])')
    args = ['check', '--game', str(folder), '--font', str(pygame_game.FONT), '--seconds', '1']
    command = pygame_game.runner_command(args)[:3] + ['-c', skip_reader, *args]
    return subprocess.run(command, cwd=str(APP), env=pygame_game._environment(True), capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=60, creationflags=NO_WINDOW)


def folder_with(root, code):
    folder = Path(root) / 'game'
    write_game(folder, code)
    return folder


def fixture(root, name):
    return folder_with(root, (FIXTURES / name).read_text(encoding='utf-8'))


def framemd5(path):
    done = subprocess.run([MEDIA.ffmpeg, '-v', 'error', '-i', str(path), '-f', 'framemd5', '-'], capture_output=True, text=True,
                          check=True, creationflags=NO_WINDOW)
    return [line.split(',')[-1].strip() for line in done.stdout.splitlines() if line and not line.startswith('#')]


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_check_moves_with_no_window(self):
        result = check_game(fixture(self.root, 'jump.py'), seconds=3)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['frames'], 180)
        self.assertEqual(result['still'], [])
        self.assertEqual(result['driver'], 'dummy')
        self.assertEqual(result['error'], '')

    def test_still_game_fails(self):
        result = check_game(fixture(self.root, 'still.py'), seconds=3)
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'still')
        self.assertEqual(result['still'], [0, 1, 2])

    def test_demo_that_stops_is_caught_over_the_scene(self):
        self.assertTrue(check_game(fixture(self.root, 'stops.py'), seconds=2)['ok'])
        result = check_game(fixture(self.root, 'stops.py'), seconds=5)
        self.assertEqual(result['error'], 'still')
        self.assertEqual(result['still'], [2, 3, 4])

    def test_crash_is_one_line_and_detail(self):
        result = check_game(fixture(self.root, 'crash.py'))
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'crashed')
        self.assertIn('ZeroDivisionError', result['detail'])
        self.assertIn('game.py', result['detail'])
        self.assertLessEqual(len(result['detail']), 4000)
        self.assertEqual(FAILED, '게임이 실행되지 않았어요.')
        self.assertEqual(pygame_runner.FAILED, FAILED)

    def test_refused_code_never_runs(self):
        folder = folder_with(self.root, OPEN_GAME)
        before = sorted(p.name for p in folder.rglob('*'))
        result = check_game(folder)
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'refused')
        self.assertIn('open', result['detail'])
        self.assertEqual(sorted(p.name for p in folder.rglob('*')), before)
        self.assertFalse((APP / 'pwned.txt').exists())

    def test_guard_blocks_at_run_time(self):
        work = self.root / 'probe'
        work.mkdir()
        env = {'SYSTEMROOT': os.environ.get('SYSTEMROOT', ''),'PYTHONPATH': str(APP), 'PYTHONUTF8': '1'}
        done = subprocess.run([sys.executable, '-s', '-B', '-c', GUARD_PROBE], cwd=str(work), env=env, capture_output=True,
                              text=True, timeout=60, creationflags=NO_WINDOW)
        results = eval(done.stdout.strip().splitlines()[-1])
        self.assertEqual(results, {'open': 'blocked', 'socket': 'blocked', 'subprocess': 'blocked', 'import': 'blocked'})
        self.assertFalse((work / 'probe.txt').exists())

    def test_runner_guard_stops_what_the_reader_missed(self):
        folder = folder_with(self.root, OPEN_GAME)
        done = run_without_reader(folder)
        result = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(result['error'], 'crashed')
        self.assertIn('PermissionError', result['detail'])
        self.assertFalse((folder / 'pwned.txt').exists())

    def test_pygame_cannot_touch_files_even_past_the_reader(self):
        outside = self.root / 'outside.png'
        folder = folder_with(self.root, REACH_GAME.replace('OUTSIDE', repr(outside.as_posix()))
                             .replace('FONT', repr(pygame_game.FONT.as_posix())))
        done = run_without_reader(folder)
        probe = next(json.loads(line[6:]) for line in done.stderr.splitlines() if line.startswith('PROBE '))
        self.assertEqual(probe['closure'], ['dict'])
        self.assertEqual(probe['globals'], [])
        self.assertEqual(set(probe['attempts'].values()), {'blocked'}, probe['attempts'])
        self.assertTrue(probe['same stub'])
        self.assertFalse(outside.exists())
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [GAME_FILE])
        self.assertTrue(json.loads(done.stdout.strip().splitlines()[-1])['ok'])

    def test_no_module_keeps_a_file_function(self):
        done = subprocess.run([sys.executable, '-s', '-B', '-c', DISARM_SCAN], cwd=str(APP), env=pygame_game._environment(True),
                              capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
        self.assertEqual(done.stdout.strip().splitlines()[-1], '[]', done.stderr)

    def test_text_draws_korean_under_guard(self):
        result = check_game(folder_with(self.root, TEXT_GAME), seconds=1)
        self.assertTrue(result['ok'], result)

    def test_timeout_kills_the_child(self):
        started = time.monotonic()
        with mock.patch.object(pygame_game, 'CHECK_TIMEOUT', 2):
            result = check_game(folder_with(self.root, LOOP_GAME))
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'timeout')
        self.assertLess(time.monotonic() - started, 30)

    def test_cancel_stops_the_child(self):
        cancel = threading.Event()
        cancel.set()
        result = check_game(folder_with(self.root, LOOP_GAME), cancel=cancel)
        self.assertEqual(result['error'], 'cancelled')

    def test_each_run_has_its_own_scene_file(self):
        # F6: a ▶ 해보기 during a check or a film must not replace the scene file that run is about to read.
        first, first_path = pygame_game._args('check', self.root, {'number': 1}, 3, 1)
        second, second_path = pygame_game._args('play', self.root, {'number': 2}, 3, 2)
        self.assertNotEqual(first_path, second_path)
        self.assertEqual(first[first.index('--scene') + 1], str(first_path))
        self.assertEqual(json.loads(first_path.read_text(encoding='utf-8'))['number'], 1)
        self.assertEqual(json.loads(second_path.read_text(encoding='utf-8'))['number'], 2)

    def test_check_removes_its_scene_file(self):
        game = fixture(self.root, 'jump.py')
        result = check_game(game, scene={'number': 1, 'title': '점프', 'show': '', 'seconds': 1}, seconds=1)
        self.assertTrue(result['ok'], result)
        self.assertEqual(list((game / '.runner').glob('scene*.json')), [])

    def test_a_new_play_removes_the_last_play_scene_file(self):
        # F6 follow-up: one play window at a time (home.play's lock), so the next play clears the last one's file.
        with mock.patch.object(pygame_game.subprocess, 'Popen') as popen:
            play_game(self.root, scene={'number': 1})
            first = Path(popen.call_args.args[0][popen.call_args.args[0].index('--scene') + 1])
            self.assertTrue(first.is_file())
            play_game(self.root, scene={'number': 2})
            second = Path(popen.call_args.args[0][popen.call_args.args[0].index('--scene') + 1])
        self.assertFalse(first.exists())
        self.assertEqual(json.loads(second.read_text(encoding='utf-8'))['number'], 2)

    def test_play_window_has_no_unread_pipe(self):
        # F9: nobody reads the play window's output; a game printing every frame would fill the pipe and freeze.
        with mock.patch.object(pygame_game.subprocess, 'Popen') as popen:
            play_game(self.root)
        options = popen.call_args.kwargs
        self.assertNotIn(subprocess.PIPE, (options['stdin'], options['stdout'], options['stderr']))

    def test_play_headless_runs_frames(self):
        process = play_game(fixture(self.root, 'jump.py'), headless_frames=30)
        out, _ = process.communicate(timeout=60)
        result = json.loads(out.strip().splitlines()[-1])
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['frames'], 30)
        self.assertEqual(result['driver'], 'dummy')


@unittest.skipUnless(HAS_FFMPEG, 'ffmpeg is not installed')
class FilmTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.game = fixture(self.root, 'jump.py')

    def tearDown(self):
        self.temp.cleanup()

    def film(self, name, **options):
        output = self.root / name
        result = film_game(self.game, output, MEDIA.ffmpeg, **options)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['output'], str(output))
        self.assertFalse(Path(str(output) + '.part').exists())
        return output

    def test_film_is_full_hd_60(self):
        output = self.film('a.mp4', seconds=2)
        done = subprocess.run([MEDIA.ffprobe, '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
                               'stream=width,height,r_frame_rate,nb_read_frames', '-of', 'json', str(output)],
                              capture_output=True, text=True, check=True, creationflags=NO_WINDOW)
        stream = json.loads(done.stdout)['streams'][0]
        self.assertEqual((stream['width'], stream['height']), (1920, 1080))
        self.assertEqual(stream['r_frame_rate'], '60/1')
        self.assertEqual(stream['nb_read_frames'], '120')

    def test_same_scene_films_the_same(self):
        scene = {'number': 2, 'title': '점프', 'show': '달린다', 'seconds': 2}
        first = framemd5(self.film('a.mp4', scene=scene, seconds=2, seed=2))
        second = framemd5(self.film('b.mp4', scene=scene, seconds=2, seed=2))
        self.assertEqual(len(first), 120)
        self.assertEqual(first, second)

    def test_film_ignores_the_clock(self):
        fast = framemd5(self.film('fast.mp4', seconds=1))
        slow = framemd5(self.film('slow.mp4', seconds=1, frame_delay=0.01))
        self.assertEqual(fast, slow)

    def test_scene_and_seed_reach_the_game(self):
        def first(name, number, seed):
            scene = {'number': number, 'title': '점프', 'show': '', 'seconds': 1}
            return framemd5(self.film(name, scene=scene, seconds=1, seed=seed))[0]
        one = first('1.mp4', 1, 1)
        self.assertNotEqual(one, first('2.mp4', 2, 2))
        self.assertNotEqual(one, first('1b.mp4', 1, 7))
        self.assertEqual(one, first('1c.mp4', 1, 1))
        self.assertEqual(list((self.game / '.runner').glob('scene*.json')), [])  # F6: each run removes its own file

    def test_failed_film_leaves_no_file(self):
        write_game(self.game, (FIXTURES / 'crash.py').read_text(encoding='utf-8'))
        output = self.root / 'crash.mp4'
        result = film_game(self.game, output, MEDIA.ffmpeg, seconds=1)
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'crashed')
        self.assertFalse(output.exists())
        self.assertFalse(Path(str(output) + '.part').exists())

    def test_film_refused_without_a_fixed_hash_seed(self):
        # A child started without PYTHONHASHSEED=0 (as a packaged build without hash_seed=0 would be) may order string
        # sets differently each run: it must not film, but checking still works (it promises no clip).
        real = pygame_game._environment

        def unseeded(headless):
            return {k: v for k, v in real(headless).items() if k != 'PYTHONHASHSEED'}

        output = self.root / 'unseeded.mp4'
        with mock.patch.object(pygame_game, '_environment', unseeded):
            result = film_game(self.game, output, MEDIA.ffmpeg, seconds=1)
            checked = check_game(self.game, seconds=1)
        self.assertFalse(result['ok'])
        self.assertEqual(result['error'], 'ffmpeg')
        self.assertIn('hash seed is not fixed', result['detail'])
        self.assertFalse(output.exists())
        self.assertFalse(Path(str(output) + '.part').exists())
        self.assertTrue(checked['ok'], checked)

    def test_bad_ffmpeg_is_reported(self):
        result = film_game(self.game, self.root / 'x.mp4', str(self.root / 'missing-ffmpeg.exe'), seconds=1)
        self.assertEqual(result['error'], 'ffmpeg')
        self.assertFalse((self.root / 'x.mp4').exists())


class GameFilesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = game_folder(self.temp.name, 'series-1')

    def tearDown(self):
        self.temp.cleanup()

    def test_folder_and_title(self):
        self.assertEqual(self.folder, Path(self.temp.name) / 'pygames' / 'series-1')
        with self.assertRaises(ValueError):
            game_folder(self.temp.name, '../x')
        self.assertEqual(read_game(self.folder), '')
        self.assertEqual(game_title((FIXTURES / 'jump.py').read_text(encoding='utf-8')), '점프 게임')
        self.assertEqual(game_title('def broken(:'), '')

    def test_versions_keep_twenty_and_restore(self):
        self.assertIsNone(keep_version(self.folder))
        names = []
        for number in range(KEEP_VERSIONS + 2):
            write_game(self.folder, f'# version {number}\n')
            names.append(keep_version(self.folder))
        kept = sorted(p.name for p in (self.folder / 'versions').iterdir())
        self.assertEqual(len(kept), KEEP_VERSIONS)
        self.assertEqual(sorted(names[2:]), kept)
        self.assertNotIn(names[0], kept)
        self.assertNotIn(names[1], kept)
        write_game(self.folder, '# changed\n')
        restore_version(self.folder, names[5])
        self.assertEqual(read_game(self.folder), '# version 5\n')
        with self.assertRaises(ValueError):
            restore_version(self.folder, '../game.py')

    def test_restore_none_removes_game(self):
        write_game(self.folder, '# made\n')
        restore_version(self.folder, None)
        self.assertFalse((self.folder / GAME_FILE).exists())
        self.assertEqual(read_game(self.folder), '')

    def test_summaries_newest_first_and_drop(self):
        for number in range(12):
            add_summary(self.folder, f'py-{number}', f'change {number}')
        self.assertEqual(summaries(self.folder), [f'change {n}' for n in range(11, 1, -1)])
        drop_summary(self.folder, 'py-11')
        self.assertEqual(summaries(self.folder, limit=2), ['change 10', 'change 9'])

    def test_change_id_follows_content(self):
        self.assertIsNone(change_id(self.folder))
        write_game(self.folder, 'a = 1\n')
        first = change_id(self.folder)
        self.assertRegex(first, r'^py-[0-9a-f]{12}$')
        self.assertEqual(change_id(self.folder), first)
        write_game(self.folder, 'a = 2\n')
        self.assertNotEqual(change_id(self.folder), first)


if __name__ == '__main__':
    unittest.main()
