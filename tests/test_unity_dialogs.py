"""Unity's question boxes answered for a run (studio/unity_dialogs.py): which boxes, which button, in which editor."""
import ctypes
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from studio import unity_dialogs

RELOAD = 'The open scene(s) have been modified externally'


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def editor(self, text):
        (self.root / 'Library').mkdir(exist_ok=True)
        (self.root / 'Library' / 'EditorInstance.json').write_text(text, encoding='utf-8')

    def test_the_editor_is_the_one_that_has_the_project_open(self):
        self.assertIsNone(unity_dialogs.editor_pid(self.root))  # no editor has it open
        self.editor(json.dumps({'process_id': 4242, 'version': '6000.3.22f1'}))
        self.assertEqual(unity_dialogs.editor_pid(self.root), 4242)
        for broken in ('', '{"version": "6000"}', '{"process_id": "many"}', '[1]'):
            self.editor(broken)
            self.assertIsNone(unity_dialogs.editor_pid(self.root), broken)
        self.assertEqual(unity_dialogs.boxes(None), [])

    def test_only_known_boxes_get_their_one_button(self):
        self.editor(json.dumps({'process_id': 4242}))
        shown = [{'window': 1, 'title': RELOAD, 'buttons': {'Reload': (11, 1), 'Ignore': (12, 2)}},
                 {'window': 2, 'title': 'Enter Safe Mode?', 'buttons': {'Enter Safe Mode': (21, 1), 'Ignore': (22, 2)}},
                 {'window': 3, 'title': RELOAD, 'buttons': {'Ignore': (32, 2)}}]   # not the box it looks like
        asked, pressed = [], []

        def push(box, button):
            pressed.append((box['window'], button))
            return True
        done = unity_dialogs.answer(self.root, look=lambda pid: asked.append(pid) or shown, push=push)
        self.assertEqual(asked, [4242])
        self.assertEqual(pressed, [(1, 'Reload')])
        self.assertEqual(done, [{'title': RELOAD, 'button': 'Reload', 'note': unity_dialogs.KNOWN[RELOAD][1]}])
        # A box that stayed after the press is not reported as answered.
        self.assertEqual(unity_dialogs.answer(self.root, look=lambda pid: shown, push=lambda box, button: False), [])
        # Every known box names a button and says in Korean what was done.
        for title, (button, note) in unity_dialogs.KNOWN.items():
            self.assertTrue(title and button and note.endswith('요.'), title)

    def test_a_windows_file_box_is_closed_by_its_cancel_button_in_any_language(self):
        # "Save everything" with a scene that has no name: Windows asks for a file, its buttons in the PC's language.
        self.editor(json.dumps({'process_id': 4242}))
        pressed = []
        for words in ('취소', 'Cancel'):
            shown = [{'window': 7, 'title': 'Save Scene', 'buttons': {'저장(S)': (71, 1), words: (72, 2), '도움말(H)': (73, 1038)}}]
            done = unity_dialogs.answer(self.root, look=lambda pid: shown, push=lambda box, button: pressed.append(button) or True)
            self.assertEqual(done, [{'title': 'Save Scene', 'button': words, 'note': unity_dialogs.KNOWN['Save Scene'][1]}])
        self.assertEqual(pressed, ['취소', 'Cancel'])
        # Without a cancel button it is another box: nothing is pressed.
        other = [{'window': 8, 'title': 'Save Scene', 'buttons': {'Save': (81, 6), "Don't Save": (82, 7)}}]
        self.assertEqual(unity_dialogs.answer(self.root, look=lambda pid: other, push=lambda box, button: 1 / 0), [])
        self.assertEqual(unity_dialogs.meant(other[0], 'Save'), 'Save')
        self.assertIsNone(unity_dialogs.meant(other[0], 'Reload'))

    def test_the_keeper_tells_what_it_answered_and_survives_a_bad_look(self):
        answers = [[{'title': RELOAD, 'button': 'Reload', 'note': '다시 불러왔어요.'}], RuntimeError('창이 닫혔어요'), []]
        looked, told = [], []

        def respond(root):
            looked.append(root)
            now = answers.pop(0) if answers else []
            if isinstance(now, Exception):
                raise now
            return now
        with unity_dialogs.Keeper(self.root, told.append, every=.02, respond=respond) as keeper:
            for _ in range(200):
                if len(looked) >= 3:
                    break
                time.sleep(.01)
        count = len(looked)
        time.sleep(.1)
        if sys.platform == 'win32':
            self.assertGreaterEqual(count, 3)
            self.assertEqual(told, ['다시 불러왔어요.'])
            self.assertEqual([one['button'] for one in keeper.answered], ['Reload'])
        self.assertEqual(len(looked), count)  # nothing looks once the run is over
        # A creator's listener that fails does not stop the keeper either.
        keeper = unity_dialogs.Keeper(self.root, lambda note: 1 / 0, respond=lambda root: [{'title': 't', 'button': 'b', 'note': 'n'}])
        keeper.look()
        self.assertEqual(len(keeper.answered), 1)


@unittest.skipUnless(sys.platform == 'win32', 'question boxes are found and pressed through Windows')
class RealBoxTest(unittest.TestCase):
    def test_a_real_box_of_this_process_is_found_and_pressed(self):
        title = f'딸깍 PD 테스트 상자 {os.getpid()}'
        result = []
        thread = threading.Thread(target=lambda: result.append(ctypes.windll.user32.MessageBoxW(0, '테스트가 곧 닫아요.', title, 1)),
                                  daemon=True)
        thread.start()
        box = None
        for _ in range(100):
            box = next((one for one in unity_dialogs.boxes(os.getpid()) if one['title'] == title), None)
            if box and len(box['buttons']) == 2:
                break
            time.sleep(.05)
        self.assertIsNotNone(box, 'the box never showed')
        self.assertEqual(sorted(number for _, number in box['buttons'].values()), [1, 2])  # OK and Cancel
        cancel = next(text for text, (_, number) in box['buttons'].items() if number == 2)
        self.assertTrue(unity_dialogs.press(box, cancel))
        thread.join(timeout=5)
        self.assertEqual(result, [2])  # the box heard Cancel
        self.assertEqual([one for one in unity_dialogs.boxes(os.getpid()) if one['title'] == title], [])


if __name__ == '__main__':
    unittest.main()
