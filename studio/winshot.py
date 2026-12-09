"""A fast-forward film of the Unity editor's own window while the AI builds a scene, for a series with no OBS scene.

Only that one window is copied (PrintWindow): never the rest of the screen, so nothing else on the PC can end up in
the video, and the window may sit behind other windows. A picture is kept only when the window changed, so minutes of
the AI thinking fold into the moments something happened. Same start()/stop() shape as obs.ObsRecorder."""
import ctypes
import json
import os
import subprocess
import threading
import time
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .store import Invalid

SIZE = (1920, 1080)
EVERY = .5            # seconds between looks at the window
FPS = 30              # of the film: each kept picture is one frame
CHANGED = .35         # mean difference (0..255) on a small grey copy that counts as "the window changed"
THUMB = (192, 108)
SHORTEST = 12         # frames; fewer is not worth a cut
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
NO_EDITOR = '유니티 창을 찾지 못했어요. 유니티에서 게임 프로젝트를 열어 주세요.'
PW_RENDERFULLCONTENT = 2
EDGE = 8


def now():
    return datetime.now(timezone.utc).isoformat()


def editor_window(root):
    """The main window of the editor that has this project open, or None."""
    if os.name != 'nt':
        return None
    try:
        pid = json.loads((Path(root) / 'Library' / 'EditorInstance.json').read_text(encoding='utf-8'))['process_id']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if owner.value == pid and name.value == 'UnityContainerWndClass' and user32.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            found.append(((rect.right - rect.left) * (rect.bottom - rect.top), hwnd))
        return True
    user32.EnumWindows(visit, None)
    return max(found)[1] if found else None


class _Header(ctypes.Structure):
    _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD), ('biSizeImage', wintypes.DWORD),
                ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                ('biClrImportant', wintypes.DWORD)]


def grab(hwnd):
    """The window's picture as an RGB image, or None (minimized, closed, or Windows would not copy it)."""
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    for function, kinds in ((user32.GetWindowDC, (ctypes.c_void_p,)), (gdi32.CreateCompatibleDC, (ctypes.c_void_p,)),
                            (gdi32.CreateCompatibleBitmap, (ctypes.c_void_p, ctypes.c_int, ctypes.c_int)),
                            (gdi32.SelectObject, (ctypes.c_void_p, ctypes.c_void_p))):
        function.restype, function.argtypes = ctypes.c_void_p, kinds
    user32.PrintWindow.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
    user32.ReleaseDC.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
    gdi32.DeleteObject.argtypes = gdi32.DeleteDC.argtypes = (ctypes.c_void_p,)
    gdi32.GetDIBits.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p,
                                ctypes.c_uint)
    if not user32.IsWindow(ctypes.c_void_p(hwnd)) or user32.IsIconic(ctypes.c_void_p(hwnd)):
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 64 or height < 64:
        return None
    window = user32.GetWindowDC(hwnd)
    memory = gdi32.CreateCompatibleDC(window)
    bitmap = gdi32.CreateCompatibleBitmap(window, width, height)
    try:
        gdi32.SelectObject(memory, bitmap)
        if not user32.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT):
            return None
        header = _Header(ctypes.sizeof(_Header), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        pixels = ctypes.create_string_buffer(width * height * 4)
        if gdi32.GetDIBits(memory, bitmap, 0, height, pixels, ctypes.byref(header), 0) != height:
            return None
        image = Image.frombuffer('RGB', (width, height), pixels, 'raw', 'BGRX', 0, 1)
        if user32.IsZoomed(ctypes.c_void_p(hwnd)):
            # A maximized window reaches a few pixels past the screen on every side: an empty rim in the copy.
            image = image.crop((EDGE, EDGE, width - EDGE, height - EDGE))
        return image
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(hwnd, window)


def fit(image, size=SIZE):
    """The picture inside the film's frame, whole, on black."""
    scale = min(size[0] / image.width, size[1] / image.height)
    inner = image.resize((max(2, round(image.width * scale)), max(2, round(image.height * scale))), Image.BILINEAR)
    if inner.size == size:
        return inner
    frame = Image.new('RGB', size, (0, 0, 0))
    frame.paste(inner, ((size[0] - inner.width) // 2, (size[1] - inner.height) // 2))
    return frame


class WindowLapse:
    """start() begins looking at the editor's window, stop() ends the film and says where it is."""

    def __init__(self, root, output, ffmpeg='ffmpeg', grabber=grab, window=editor_window, every=EVERY):
        self.root, self.output, self.ffmpeg = Path(root), Path(output), ffmpeg
        self.grabber, self.window, self.every = grabber, window, every
        self.frames = 0
        self._stop = threading.Event()
        self._thread = self._process = None

    def check(self):
        if self.window(self.root) is None:
            raise Invalid(NO_EDITOR)

    def start(self):
        hwnd = self.window(self.root)
        if hwnd is None:
            raise Invalid(NO_EDITOR)
        self.output.parent.mkdir(parents=True, exist_ok=True)
        self._process = subprocess.Popen(
            [self.ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{SIZE[0]}x{SIZE[1]}', '-r', str(FPS),
             '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
             str(self.output)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self._thread = threading.Thread(target=self._look, args=(hwnd,), daemon=True)
        self._thread.start()
        return {'startedAt': now(), 'startedEpoch': time.time(), 'previousScene': None, 'lapse': True}

    def _look(self, hwnd):
        last = None
        while not self._stop.is_set():
            began = time.monotonic()
            try:
                image = self.grabber(hwnd)
                if image is not None:
                    small = image.resize(THUMB, Image.BILINEAR).convert('L')
                    if last is None or ImageStat.Stat(ImageChops.difference(small, last)).mean[0] > CHANGED:
                        last = small
                        self._process.stdin.write(fit(image).tobytes())
                        self.frames += 1
            except (OSError, ValueError):
                break  # ffmpeg went away, or the window did: the film ends with what it has
            self._stop.wait(max(.05, self.every - (time.monotonic() - began)))

    def stop(self, started=None):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=10)
        error = None
        if self._process is not None:
            try:
                self._process.stdin.close()
                self._process.wait(timeout=60)
            except (OSError, subprocess.TimeoutExpired):
                self._process.kill()
            if self._process.returncode:
                error = '유니티 창 빨리 감기 영상을 저장하지 못했어요.'
        if not error and self.frames < SHORTEST:
            error = '유니티 창이 거의 바뀌지 않아서 빨리 감기 영상을 남기지 않았어요.'
        if error:
            self.output.unlink(missing_ok=True)
            return {'path': None, 'stoppedAt': now(), 'error': error}
        return {'path': str(self.output), 'stoppedAt': now(), 'frames': self.frames}
