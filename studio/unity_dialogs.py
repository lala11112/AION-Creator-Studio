"""Unity's question boxes, answered while the app works in the editor.

Nobody sits at the editor while the AI builds a scene. A box that waits for a click there leaves every Unity command
without an answer, and the scene ends as "needs a check" although its code was written. The app's own undo of a scene
does this: it puts the scene file back as git has it, and Unity asks whether to reload the open scene (seen 12/9).
So does the AI's "save everything" while a scene without a name is open: Windows asks where to save it (seen 12/9).

Only boxes listed in KNOWN are answered, each with the one button that is right for a build, and only in the editor
that has this game open (Library/EditorInstance.json names its process). Any other box is left for the creator.
Windows only; elsewhere nothing is found and nothing is pressed.
"""
import ctypes
import json
import sys
import threading
import time
from pathlib import Path

CANCEL = 2      # the number Windows gives a box's cancel button, whatever language its words are in
# Title of the box -> the button to press (its words, or its number where Windows writes the words in the PC's
# language) and what to tell the creator.
KNOWN = {
    # The file on disk is what git has (the app's own undo, or the AI's edit): the editor must show that.
    'The open scene(s) have been modified externally': ('Reload', '바깥에서 바뀐 씬을 유니티가 다시 불러오게 했어요.'),
    # A scene without a name was open when everything was saved: nobody is there to pick a file, and what the game
    # needs is already in files with names.
    'Save Scene': (CANCEL, '이름 없는 씬을 어디에 저장할지 묻는 창을 닫았어요.'),
}
DIALOG_CLASS = '#32770'
WM_COMMAND, BM_CLICK = 0x0111, 0x00F5
EVERY = 3.0     # seconds between looks while a build runs
CLOSES = 3.0    # seconds a pressed box is given to go away


def editor_pid(root):
    """The process of the editor that has this Unity project open, or None."""
    try:
        return int(json.loads((Path(root) / 'Library' / 'EditorInstance.json').read_text(encoding='utf-8'))['process_id'])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _windows():
    return sys.platform == 'win32'


def _text(user32, window):
    length = user32.GetWindowTextLengthW(window)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(window, buffer, length + 1)
    return buffer.value


def _class(user32, window):
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, buffer, 256)
    return buffer.value


def boxes(pid):
    """The question boxes a process shows: [{'window', 'title', 'buttons': {text: (window, id)}}]."""
    if not _windows() or not pid:
        return []
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []

    def top(window, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(window) and _class(user32, window) == DIALOG_CLASS:
            buttons = {}

            def child(control, _):
                if _class(user32, control) == 'Button' and _text(user32, control):
                    buttons[_text(user32, control).replace('&', '')] = (control, user32.GetDlgCtrlID(control))
                return True
            user32.EnumChildWindows(window, each(child), 0)
            found.append({'window': window, 'title': _text(user32, window), 'buttons': buttons})
        return True
    user32.EnumWindows(each(top), 0)
    return found


def press(box, button, pause=time.sleep):
    """Press a button of a box; True when the box went away."""
    user32 = ctypes.windll.user32
    control, number = box['buttons'][button]
    # As the box itself hears a click, so it works without the box being in front.
    user32.PostMessageW(box['window'], WM_COMMAND, number & 0xFFFF, control)
    waited = 0.0
    while waited < CLOSES:
        if not user32.IsWindow(box['window']):
            return True
        pause(.1)
        waited += .1
    user32.PostMessageW(control, BM_CLICK, 0, 0)
    pause(.5)
    return not user32.IsWindow(box['window'])


def meant(box, wanted):
    """The words on the button that is wanted, given as its words or as its number; None when the box has no such."""
    if isinstance(wanted, int):
        return next((words for words, (_, number) in box['buttons'].items() if number == wanted), None)
    return wanted if wanted in box['buttons'] else None


def answer(root, known=None, look=boxes, push=press):
    """Answer every known box of the editor that has this project open: [{'title', 'button', 'note'}] of those that
    went away."""
    known = KNOWN if known is None else known
    done = []
    for box in look(editor_pid(root)):
        wanted, note = known.get(box['title'], (None, None))
        button = meant(box, wanted)
        if button and push(box, button):
            done.append({'title': box['title'], 'button': button, 'note': note})
    return done


class Keeper:
    """Looks for known boxes every few seconds while a build runs, and tells what it answered: told(note).
    Used as `with Keeper(root, told):`; a look that fails is only skipped."""

    def __init__(self, root, told=None, every=EVERY, respond=answer):
        self.root, self.told, self.every, self.respond = root, told, every, respond
        self.answered = []
        self._stop = threading.Event()
        self._thread = None

    def look(self):
        try:
            done = self.respond(self.root)
        except Exception:  # a window that closed while it was read, a process that ended
            return
        for one in done:
            self.answered.append(one)
            if self.told:
                try:
                    self.told(one['note'])
                except Exception:
                    pass

    def _run(self):
        while not self._stop.wait(self.every):
            self.look()

    def __enter__(self):
        if _windows():
            self._thread = threading.Thread(target=self._run, name='unity-dialogs', daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.every + CLOSES + 2)
        return False
