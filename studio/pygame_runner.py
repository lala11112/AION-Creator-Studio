"""Child process that checks, films or plays one small pygame game. Standard library, pygame and pygame_safety only.

    python -m studio.pygame_runner check|film|play --game DIR --font TTF [--scene JSON] [--seconds S] [--seed N]
        [--out MP4 --ffmpeg EXE] [--frames N] [--frame-delay S]

The runner owns the loop, the clock, the keys and the random seed, so the same game and scene always give the same
frames. The last stdout line is one JSON object; the game's own print() goes to stderr."""
import argparse
import importlib
import io
import json
import linecache
import os
import random
import subprocess
import sys
import tempfile
import time
import traceback
import types
from pathlib import Path

from .pygame_safety import ALLOWED_MODULES, check_source, read_title

SIZE = (960, 540)
FPS = 60
KEYS = ('left', 'right', 'up', 'down', 'space', 'z', 'x', 'enter')
PLAY_HINT = '방향키와 스페이스로 해 봐요. Esc로 닫아요.'
FAILED = '게임이 실행되지 않았어요.'
DETAIL_LIMIT = 4000
GAME_FILE = 'game.py'
BLOCKED_EVENTS = ('open', 'compile', 'sys._getframe', 'sys.settrace', 'sys.setprofile')
BLOCKED_PREFIXES = ('os.', 'subprocess.', 'socket.', 'shutil.', 'ctypes.', 'winreg.', 'msvcrt.', '_winapi.', 'webbrowser.',
                    'urllib.', 'http.')
# Functions that read or write files, fonts, sounds or the clipboard without an audit event, or that bring a disarmed
# extension module's original functions back (_imp, reload). Replaced before the game runs (see _disarm).
FILE_FUNCTIONS = {
    'pygame.image': ('load', 'load_animation', 'load_basic', 'load_extended', 'load_sized_svg', 'save', 'save_extended'),
    'pygame.imageext': ('load_extended', 'save_extended'),
    'pygame.font': ('Font', 'SysFont', 'match_font', 'get_fonts'),
    'pygame.sysfont': ('SysFont', 'match_font', 'get_fonts', 'font_constructor', 'create_aliases', 'initsysfonts',
                       'initsysfonts_win32', 'initsysfonts_unix', 'initsysfonts_darwin'),
    'pygame.mixer': ('Sound', 'init', 'pre_init', 'set_soundfont', 'get_soundfont'),
    'pygame.mixer_music': ('load', 'queue', 'play', 'get_metadata'),
    'pygame.scrap': ('init', 'get', 'get_text', 'put', 'put_text', 'set_mode', 'contains', 'get_types', 'has_text', 'lost'),
    'pygame.pkgdata': ('getResource', 'resource_stream', 'resource_exists'),
    'pygame.system': ('get_pref_path',),
    'pygame.cursors': ('load_xbm',),
    '_imp': ('create_dynamic', 'exec_dynamic', 'create_builtin', 'exec_builtin'),
    'importlib': ('reload',),
}


class FfmpegStopped(Exception):
    pass


class ContractError(Exception):
    pass


def install_guard(game_code):
    """Turns on the audit hook. Python offers no way to remove an audit hook, so it stays on until the process ends."""
    modules = sys.modules

    def guard(event, args):
        if event == 'import':
            if args[0] not in modules:
                raise PermissionError(f'The game may not import {args[0]}.')
        elif event == 'exec':
            if args[0] is not game_code:
                raise PermissionError('The game may not run other code.')
        elif event in BLOCKED_EVENTS or event.startswith(BLOCKED_PREFIXES):
            raise PermissionError(f'The game may not use {event}.')

    sys.addaudithook(guard)


def _arguments(argv):
    parser = argparse.ArgumentParser(prog='pygame_runner')
    parser.add_argument('mode', choices=('check', 'film', 'play'))
    parser.add_argument('--game', required=True)
    parser.add_argument('--font', required=True)
    parser.add_argument('--scene')
    parser.add_argument('--seconds', type=float, default=3)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--out')
    parser.add_argument('--ffmpeg')
    parser.add_argument('--frames', type=int)
    parser.add_argument('--frame-delay', type=float, default=0)
    return parser.parse_args(argv)


def _detail():
    return traceback.format_exc()[-DETAIL_LIMIT:]


def _bare(function, **names):
    """The same function, but its globals hold only the given builtins: not this module, not pygame."""
    return types.FunctionType(function.__code__, {'__builtins__': names}, function.__name__, function.__defaults__,
                              function.__closure__)


def _refused(*args, **kwargs):
    raise PermissionError('The game may not read or write files.')


def _disarm():
    """Second layer for pygame: its file functions go through SDL in C and raise no audit event, so they are swapped
    for a refusing stub everywhere a loaded module names them. Runs after the runner made everything it needs."""
    refused = _bare(_refused, PermissionError=PermissionError)
    originals = [getattr(sys.modules[module], name) for module, names in FILE_FUNCTIONS.items() if module in sys.modules
                 for name in names if hasattr(sys.modules[module], name)]
    for module_name, module in list(sys.modules.items()):
        if not (module_name.startswith('pygame') or module_name in FILE_FUNCTIONS):
            continue
        for key, value in list(vars(module).items()):
            if any(value is original for original in originals):
                setattr(module, key, refused)


def _text_function(pygame, data):
    # Every size is made now, before the guard and _disarm; the function the game gets closes over this dict only.
    fonts = {size: pygame.font.Font(io.BytesIO(data), size) for size in range(12, 121)}

    def text(screen, words, pos, size=28, color=(255, 255, 255), center=False):
        image = fonts[max(12, min(120, int(size)))].render(str(words), True, color)
        rect = image.get_rect(center=pos) if center else image.get_rect(topleft=pos)
        screen.blit(image, rect)
        return rect

    return _bare(text, max=max, min=min, int=int, str=str)


def _start_ffmpeg(ffmpeg, output, log):
    command = [ffmpeg, '-v', 'error', '-nostats', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{SIZE[0]}x{SIZE[1]}',
               '-r', str(FPS), '-i', '-', '-vf', 'scale=1920:1080:flags=neighbor', '-c:v', 'libx264', '-preset', 'veryfast',
               '-crf', '20', '-pix_fmt', 'yuv420p', '-an', '-f', 'mp4', output]
    return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _load(code, namespace, scene, seed):
    """Runs the game file and builds Game(scene). Returns (game, demo) or raises."""
    exec(code, namespace)
    game_class, demo = namespace.get('Game'), namespace.get('demo')
    if not (isinstance(game_class, type) and callable(getattr(game_class, 'update', None))
            and callable(getattr(game_class, 'draw', None)) and callable(demo)):
        raise ContractError('Define class Game with the methods update(self, dt, keys) and draw(self, screen), and a '
                            'top-level function demo(scene, t).')
    random.seed(seed)
    return game_class(scene), demo


def _film_frames(pygame, game, demo, scene, total, delay, ffmpeg, result):
    """check and film: frames come from demo(), not from a clock. Returns the seconds where the picture stood still."""
    screen = pygame.Surface(SIZE)
    allowed = frozenset(KEYS)
    still, first, moved = [], None, False
    for frame in range(total):
        keys = frozenset(demo(scene, frame / FPS)) & allowed
        game.update(1 / FPS, keys)
        screen.fill((0, 0, 0))
        game.draw(screen)
        data = pygame.image.tobytes(screen, 'RGB')
        if frame % FPS == 0:
            if frame and not moved:
                still.append(frame // FPS - 1)
            first, moved = data, False
        elif not moved and data != first:
            moved = True
        if ffmpeg is not None:
            try:
                ffmpeg.stdin.write(data)
            except OSError:
                raise FfmpegStopped() from None
        result['frames'] = frame + 1
        if delay:
            time.sleep(delay)
    if not moved and total - (total - 1) // FPS * FPS >= 2:
        still.append((total - 1) // FPS)
    return still


def _play_frames(pygame, screen, game, text, total, failed, result):
    codes = {name: pygame.key.key_code('return' if name == 'enter' else name) for name in KEYS}
    clock = pygame.time.Clock()
    for frame in range(total):
        events = pygame.event.get()
        if any(e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE) for e in events):
            break
        if not failed:
            try:
                pressed = pygame.key.get_pressed()
                game.update(1 / FPS, frozenset(name for name, code in codes.items() if pressed[code]))
                screen.fill((0, 0, 0))
                game.draw(screen)
            except BaseException:
                failed = True
                result.update(error='crashed', detail=_detail())
        if failed:
            screen.fill((0, 0, 0))
            text(screen, FAILED, (SIZE[0] // 2, SIZE[1] // 2), 32, center=True)
        elif frame < 5 * FPS:
            pygame.draw.rect(screen, (0, 0, 0), (0, SIZE[1] - 56, SIZE[0], 56))
            text(screen, PLAY_HINT, (SIZE[0] // 2, SIZE[1] - 28), 24, center=True)
        pygame.display.flip()
        clock.tick(FPS)
        result['frames'] = frame + 1
    return not failed


def _run(args, result):
    folder = Path(args.game).resolve()
    code = (folder / GAME_FILE).read_text(encoding='utf-8')
    reasons = check_source(code)
    if reasons:
        result.update(error='refused', detail='\n'.join(reasons)[:DETAIL_LIMIT])
        return
    headless = args.mode != 'play' or args.frames is not None
    if headless:
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
    os.environ['SDL_AUDIODRIVER'] = 'dummy'
    os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
    pygame = importlib.import_module('pygame')
    for name in ALLOWED_MODULES:
        importlib.import_module(name)
    pygame.display.init()
    pygame.font.init()
    result['driver'] = pygame.display.get_driver()
    text = _text_function(pygame, Path(args.font).read_bytes())
    scene = json.loads(Path(args.scene).read_text(encoding='utf-8')) if args.scene else None
    total = args.frames if args.frames is not None else max(1, round(args.seconds * FPS))
    ffmpeg = log = screen = None
    if args.mode == 'film':
        if sys.flags.hash_randomization:   # string sets could come out in another order: not the same video every time
            result.update(error='ffmpeg', detail='The hash seed is not fixed (PYTHONHASHSEED=0, or hash_seed=0 in the packaged '
                                                 'engine), so the same game could film a different video. Nothing was filmed.')
            return
        log = tempfile.TemporaryFile()
        try:
            ffmpeg = _start_ffmpeg(args.ffmpeg, args.out, log)
        except OSError as error:
            result.update(error='ffmpeg', detail=str(error)[:DETAIL_LIMIT])
            return
    if args.mode == 'play':
        screen = pygame.display.set_mode(SIZE)
        pygame.display.set_caption(read_title(code) or 'Game')
    compiled = compile(code, GAME_FILE, 'exec')
    linecache.cache[GAME_FILE] = (len(code), None, code.splitlines(True), GAME_FILE)
    os.chdir(folder)
    _disarm()
    install_guard(compiled)
    sys.stdout = sys.stderr
    game = demo = None
    try:
        game, demo = _load(compiled, {'__name__': 'game', 'text': text}, scene, args.seed)
    except ContractError as error:
        result.update(error='contract', detail=str(error))
    except BaseException:
        result.update(error='crashed', detail=_detail())
    if args.mode == 'play':
        result['ok'] = _play_frames(pygame, screen, game, text, total, game is None, result)
        return
    if game is not None:
        try:
            still = _film_frames(pygame, game, demo, scene, total, args.frame_delay, ffmpeg, result)
            if still:
                result.update(still=still, error='still',
                              detail='The picture did not change during second(s) ' + ', '.join(map(str, still)) +
                              '. Make demo(scene, t) keep something moving on screen in every second of the scene.')
        except FfmpegStopped:
            result['error'] = 'ffmpeg'
        except BaseException:
            result.update(error='crashed', detail=_detail())
    if ffmpeg is not None:
        try:
            ffmpeg.stdin.close()
        except OSError:
            pass
        if ffmpeg.wait() != 0 and result['error'] in ('', 'ffmpeg'):
            log.seek(0)
            result.update(error='ffmpeg', detail=log.read().decode('utf-8', 'replace')[-DETAIL_LIMIT:])
    result['ok'] = not result['error']


def main(argv):
    output = sys.stdout
    args = _arguments(argv)
    result = {'ok': False, 'frames': 0, 'seconds': 0.0, 'still': [], 'driver': '', 'error': '', 'detail': ''}
    started = time.monotonic()
    try:
        _run(args, result)
    except BaseException:
        result.update(ok=False, error=result['error'] or 'crashed', detail=_detail())
    result['seconds'] = round(time.monotonic() - started, 3)
    output.write(json.dumps(result) + '\n')
    output.flush()
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
